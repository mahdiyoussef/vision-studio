"""Multi-Format Dataset & Annotation Import Service.

Parses external CV annotation formats and ingests them into the project:
- Pascal VOC XML (<annotation><object><bndbox>)
- CVAT XML 1.1 (<image><box label="..." xtl="..." ytl="..." xbr="..." ybr="...">)
- LabelMe JSON (shapes: [{ label, points, shape_type }])
- YOLO txt format (class_idx x_center y_center width height)
- COCO JSON (images, categories, annotations)
"""
import asyncio
import json
from math import isfinite
import xml.etree.ElementTree as ET
from typing import Dict, Any, List, Tuple
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from apps.backend.src.shared.models import Project, ProjectClass, Annotation, MediaAsset
from apps.backend.src.shared.schemas import AnnotationCreate
from apps.backend.src.modules.labeling.infrastructure.annotation_state_queries import lock_annotation_image
from apps.backend.src.modules.labeling.domain.annotation_validation import check_polygon_budget, coordinates, point_geometry, validated_annotation
from apps.backend.src.modules.projects.application.project_classes import lock_project


def parse_pascal_voc(xml_content: str, img_width: float = 1.0, img_height: float = 1.0) -> List[Dict[str, Any]]:
    """Parse Pascal VOC XML string and return list of normalized boxes."""
    root = ET.fromstring(xml_content)
    size_elem = root.find("size")
    if size_elem is not None:
        w_el = size_elem.find("width")
        h_el = size_elem.find("height")
        if w_el is not None and w_el.text:
            img_width = float(w_el.text) or img_width
        if h_el is not None and h_el.text:
            img_height = float(h_el.text) or img_height

    items = []
    for obj in root.findall("object"):
        name_elem = obj.find("name")
        name = name_elem.text.strip() if name_elem is not None and name_elem.text else "object"
        bndbox = obj.find("bndbox")
        if bndbox is not None:
            xmin = float(bndbox.find("xmin").text) # type: ignore
            ymin = float(bndbox.find("ymin").text) # type: ignore
            xmax = float(bndbox.find("xmax").text) # type: ignore
            ymax = float(bndbox.find("ymax").text) # type: ignore

            # Normalize coordinates [0, 1]
            nx = xmin / img_width
            ny = ymin / img_height
            nw = (xmax - xmin) / img_width
            nh = (ymax - ymin) / img_height

            items.append({
                "class_name": name,
                "annotation_type": "box",
                "bbox": {"x": round(nx, 4), "y": round(ny, 4), "w": round(nw, 4), "h": round(nh, 4)},
                "coordinates": {"x": round(nx, 4), "y": round(ny, 4), "w": round(nw, 4), "h": round(nh, 4)},
                "area": round(nw * nh, 4),
            })
    return items


def parse_cvat_xml(xml_content: str, *, single_image: bool = False) -> List[Dict[str, Any]]:
    """Parse CVAT XML 1.1 annotations."""
    root = ET.fromstring(xml_content)
    if single_image and len(root.findall("image")) != 1:
        raise ValueError("Import one CVAT image at a time from this screen.")
    items = []

    for img in root.findall("image"):
        img_w = float(img.get("width", 1.0))
        img_h = float(img.get("height", 1.0))

        for box in img.findall("box"):
            label = box.get("label", "unnamed")
            xtl = float(box.get("xtl", 0.0))
            ytl = float(box.get("ytl", 0.0))
            xbr = float(box.get("xbr", 0.0))
            ybr = float(box.get("ybr", 0.0))

            nx = xtl / img_w
            ny = ytl / img_h
            nw = (xbr - xtl) / img_w
            nh = (ybr - ytl) / img_h

            items.append({
                "class_name": label,
                "annotation_type": "box",
                "bbox": {"x": round(nx, 4), "y": round(ny, 4), "w": round(nw, 4), "h": round(nh, 4)},
                "coordinates": {"x": round(nx, 4), "y": round(ny, 4), "w": round(nw, 4), "h": round(nh, 4)},
                "area": round(nw * nh, 4),
            })
    return items


LABELME_SHAPES = {
    "rectangle": "box", "polygon": "polygon", "circle": "circle",
    "point": "point", "line": "line", "linestrip": "polyline",
}


def parse_labelme_json(json_content: str) -> List[Dict[str, Any]]:
    """Return LabelMe shapes with coordinates normalized to their source image."""
    data = json.loads(json_content)
    width, height = float(data.get("imageWidth", 1.0)), float(data.get("imageHeight", 1.0))
    if not all(isfinite(value) and value > 0 for value in (width, height)):
        raise ValueError("LabelMe image dimensions must be positive.")
    shapes = data.get("shapes")
    if not isinstance(shapes, list) or not 1 <= len(shapes) <= 3000:
        raise ValueError("Choose a file containing 1–3000 supported annotations.")
    check_polygon_budget(shape.get("points") for shape in shapes if shape.get("shape_type", "polygon") == "polygon")

    items = []
    for shape in shapes:
        shape_type = LABELME_SHAPES.get(shape.get("shape_type", "polygon"))
        if shape_type is None:
            raise ValueError("Unsupported LabelMe shape type.")
        points = shape["points"]
        if shape_type == "box":
            if not isinstance(points, list) or len(points) != 2:
                raise ValueError("A rectangle needs two opposite corners.")
            (x1, y1), (x2, y2) = (coordinates(point) for point in points)
            bbox = dict(x=min(x1, x2), y=min(y1, y2), w=abs(x2 - x1), h=abs(y2 - y1))
            shape_coordinates = None
            area = bbox["w"] * bbox["h"]
        else:
            geometry = point_geometry(shape_type, points)
            bbox, area = geometry["bbox"], geometry["area"]
            shape_coordinates = {"points": [[x / width, y / height] for x, y in geometry["coordinates"]["points"]]}
        normalized_bbox = {key: value / (width if key in {"x", "w"} else height) for key, value in bbox.items()}
        items.append({
            "class_name": shape["label"], "annotation_type": shape_type, "bbox": normalized_bbox,
            "coordinates": shape_coordinates or normalized_bbox, "area": area / (width * height),
        })
    return items


def detect_annotation_format(content: str) -> str:
    """Auto-detect format from raw file text."""
    stripped = content.strip()
    if stripped.startswith("<annotation"):
        return "pascal_voc"
    if "<annotations>" in stripped or "<image" in stripped and "<box" in stripped:
        return "cvat_xml"
    if stripped.startswith("{") and "shapes" in stripped:
        return "labelme"
    if stripped.startswith("{") and ("images" in stripped or "categories" in stripped):
        return "coco"
    return "unknown"


def parse_annotation_file(raw_content, forced_format):
    fmt = detect_annotation_format(raw_content) if forced_format == "auto" else forced_format
    if fmt in {"pascal_voc", "cvat_xml"} and "<!DOCTYPE" in raw_content.upper():
        raise ValueError("Annotation XML cannot contain a document type declaration.")
    if fmt == "pascal_voc":
        return parse_pascal_voc(raw_content)
    if fmt == "cvat_xml":
        return parse_cvat_xml(raw_content, single_image=True)
    if fmt == "labelme":
        return parse_labelme_json(raw_content)
    raise ValueError("Unsupported annotation file format.")


async def preview_external_annotations(
    project_id: str,
    media_id: str,
    raw_content: str,
    db: AsyncSession,
    forced_format: str = "auto",
):
    items = await asyncio.to_thread(parse_annotation_file, raw_content, forced_format)
    if not 1 <= len(items) <= 3000:
        raise ValueError("Choose a file containing 1–3000 supported annotations.")
    check_polygon_budget(item["coordinates"].get("points") for item in items if item["annotation_type"] == "polygon")
    media = await db.get(MediaAsset, media_id)
    if media is None or media.project_id != project_id:
        raise HTTPException(404, "Image not found in this project.")
    if not media.width or not media.height:
        raise ValueError("The image dimensions are unavailable.")
    project = await db.get(Project, project_id)
    if project is None:
        raise ValueError("Project not found")

    classes = sorted(project.classes, key=lambda row: row.name.casefold())
    lower_classes = {row.name.casefold(): row.id for row in classes}
    seen = {}
    shapes = []
    losses = []
    for index, item in enumerate(items):
        name = item["class_name"].strip()
        key = name.casefold()
        destination = lower_classes.get(key)
        if destination is None:
            losses.append({
                "index": index,
                "reason": "A new project label would be created.",
            })
        bbox = item["bbox"]
        pixel_bbox = {
            key: value * (media.width if key in ("x", "w") else media.height)
            for key, value in bbox.items()
        }
        if not destination:
            status = "new_label"
        else:
            status = "mapped"
        shapes.append({
            "index": index,
            "class_name": name,
            "class_id": destination,
            "annotation_type": item["annotation_type"],
            "bbox": pixel_bbox,
            "area": item["area"],
            "status": status,
        })
        seen.setdefault(key, name)
    categories = [
        {
            "name": name,
            "class_id": lower_classes.get(name.casefold()),
            "count": sum(item["class_name"].casefold() == name.casefold() for item in items),
        }
        for name in seen.values()
    ]
    return {
        "format": detect_annotation_format(raw_content),
        "source_width": None,
        "source_height": None,
        "media_id": media_id,
        "categories": categories,
        "shapes": shapes,
        "losses": losses,
        "ready": len(shapes),
    }


async def import_annotations_to_media(
    project_id: str,
    media_id: str,
    raw_content: str,
    db: AsyncSession,
    forced_format: str = "auto",
    mapping: dict[str, str | None] | None = None,
) -> Tuple[int, List[str]]:
    """Parse content and import annotations into a target media asset."""
    items = await asyncio.to_thread(parse_annotation_file, raw_content, forced_format)
    if not 1 <= len(items) <= 3000:
        raise ValueError("Choose a file containing 1–3000 supported annotations.")
    check_polygon_budget(item["coordinates"].get("points") for item in items if item["annotation_type"] == "polygon")
    await lock_project(db, project_id)
    media = await lock_annotation_image(media_id, db)
    if media is None or media.project_id != project_id:
        raise HTTPException(404, "Image not found in this project.")
    if not media.width or not media.height:
        raise ValueError("The image dimensions are unavailable.")

    # Fetch project and existing classes
    proj_q = select(Project).where(Project.id == project_id)
    proj_res = await db.execute(proj_q)
    proj = proj_res.scalar_one_or_none()
    if not proj:
        raise ValueError(f"Project not found: {project_id}")

    class_map = {c.name.casefold(): c.id for c in proj.classes}
    mapped_names = {
        str(name).casefold(): destination
        for name, destination in (mapping or {}).items()
    }
    new_classes = []

    # Palette for new classes
    colors = ["#10B981", "#3B82F6", "#F59E0B", "#8B5CF6", "#EC4899", "#06B6D4"]

    imported_count = 0
    for it in items:
        c_name = it["class_name"].strip()
        if not c_name or len(c_name) > 100:
            raise ValueError("Use non-empty annotation label names up to 100 characters.")
        key = c_name.casefold()
        if mapping is not None:
            destination = mapped_names.get(key)
            if destination is None:
                continue
            if destination not in class_map.values():
                raise ValueError("Annotation label mappings must reference project labels.")
            if key not in class_map:
                class_map[key] = destination
        if key not in class_map:
            # Create project class
            new_cls = ProjectClass(
                project_id=project_id,
                name=c_name,
                color=colors[len(class_map) % len(colors)],
            )
            db.add(new_cls)
            await db.flush()
            class_map[key] = new_cls.id
            new_classes.append(c_name)

        shape_type = it["annotation_type"]
        if shape_type == "box":
            bbox = {key: value * (media.width if key in ("x", "w") else media.height) for key, value in it["bbox"].items()}
            shape = bbox
        else:
            points = [[x * media.width, y * media.height] for x, y in it["coordinates"]["points"]]
            geometry = point_geometry(shape_type, points)
            shape, bbox = geometry["coordinates"], geometry["bbox"]
        incoming = AnnotationCreate(
            project_class_id=class_map[key],
            annotation_type=shape_type,
            coordinates=shape,
            bbox=bbox,
        )
        geometry = validated_annotation(incoming, media.width, media.height)
        ann = Annotation(
            media_id=media_id, project_class_id=incoming.project_class_id,
            annotation_type=incoming.annotation_type, **geometry,
        )
        db.add(ann)
        imported_count += 1

    media.annotation_status = "completed"
    await db.commit()
    return imported_count, new_classes
