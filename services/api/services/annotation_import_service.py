"""Multi-Format Dataset & Annotation Import Service.

Parses external CV annotation formats and ingests them into the project:
- Pascal VOC XML (<annotation><object><bndbox>)
- CVAT XML 1.1 (<image><box label="..." xtl="..." ytl="..." xbr="..." ybr="...">)
- LabelMe JSON (shapes: [{ label, points, shape_type }])
- YOLO txt format (class_idx x_center y_center width height)
- COCO JSON (images, categories, annotations)
"""
import json
import xml.etree.ElementTree as ET
from typing import Dict, Any, List, Tuple
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from services.api.models import Project, ProjectClass, MediaAsset, Annotation


def parse_pascal_voc(xml_content: str, img_width: float = 1.0, img_height: float = 1.0) -> List[Dict[str, Any]]:
    """Parse Pascal VOC XML string and return list of normalized boxes."""
    root = ET.fromstring(xml_content)
    size_elem = root.find("size")
    if size_elem is not None:
        w_el = size_elem.find("width")
        h_el = size_elem.find("height")
        if w_el is not None and w_el.text: img_width = float(w_el.text) or img_width
        if h_el is not None and h_el.text: img_height = float(h_el.text) or img_height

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


def parse_cvat_xml(xml_content: str) -> List[Dict[str, Any]]:
    """Parse CVAT XML 1.1 annotations."""
    root = ET.fromstring(xml_content)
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


def parse_labelme_json(json_content: str) -> List[Dict[str, Any]]:
    """Parse LabelMe JSON format (boxes and polygons)."""
    data = json.loads(json_content)
    img_w = float(data.get("imageWidth", 1.0)) or 1.0
    img_h = float(data.get("imageHeight", 1.0)) or 1.0
    shapes = data.get("shapes", [])

    items = []
    for shape in shapes:
        label = shape.get("label", "object")
        points = shape.get("points", [])
        shape_type = shape.get("shape_type", "polygon")

        if shape_type == "rectangle" and len(points) >= 2:
            x1, y1 = points[0]
            x2, y2 = points[1]
            xmin, xmax = min(x1, x2), max(x1, x2)
            ymin, ymax = min(y1, y2), max(y1, y2)

            nx = xmin / img_w
            ny = ymin / img_h
            nw = (xmax - xmin) / img_w
            nh = (ymax - ymin) / img_h

            items.append({
                "class_name": label,
                "annotation_type": "box",
                "bbox": {"x": round(nx, 4), "y": round(ny, 4), "w": round(nw, 4), "h": round(nh, 4)},
                "coordinates": {"x": round(nx, 4), "y": round(ny, 4), "w": round(nw, 4), "h": round(nh, 4)},
                "area": round(nw * nh, 4),
            })
        elif len(points) >= 3:
            # Normalized polygon points
            norm_points = [[round(p[0] / img_w, 4), round(p[1] / img_h, 4)] for p in points]
            xs = [p[0] for p in norm_points]
            ys = [p[1] for p in norm_points]
            bx = min(xs)
            by = min(ys)
            bw = max(xs) - bx
            bh = max(ys) - by

            items.append({
                "class_name": label,
                "annotation_type": "polygon",
                "bbox": {"x": bx, "y": by, "w": bw, "h": bh},
                "coordinates": {"points": norm_points},
                "area": round(bw * bh, 4),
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


async def import_annotations_to_media(
    project_id: str,
    media_id: str,
    raw_content: str,
    db: AsyncSession,
    forced_format: str = "auto"
) -> Tuple[int, List[str]]:
    """Parse content and import annotations into a target media asset."""
    fmt = detect_annotation_format(raw_content) if forced_format == "auto" else forced_format

    if fmt == "pascal_voc":
        items = parse_pascal_voc(raw_content)
    elif fmt == "cvat_xml":
        items = parse_cvat_xml(raw_content)
    elif fmt == "labelme":
        items = parse_labelme_json(raw_content)
    else:
        raise ValueError(f"Unsupported or unrecognized annotation format: {fmt}")

    # Fetch project and existing classes
    proj_q = select(Project).where(Project.id == project_id)
    proj_res = await db.execute(proj_q)
    proj = proj_res.scalar_one_or_none()
    if not proj:
        raise ValueError(f"Project not found: {project_id}")

    class_map = {c.name.lower(): c.id for c in proj.classes}
    new_classes = []

    # Palette for new classes
    colors = ["#10B981", "#3B82F6", "#F59E0B", "#8B5CF6", "#EC4899", "#06B6D4"]

    imported_count = 0
    for it in items:
        c_name = it["class_name"]
        if c_name.lower() not in class_map:
            # Create project class
            new_cls = ProjectClass(
                project_id=project_id,
                name=c_name,
                color=colors[len(class_map) % len(colors)],
            )
            db.add(new_cls)
            await db.flush()
            class_map[c_name.lower()] = new_cls.id
            new_classes.append(c_name)

        ann = Annotation(
            media_id=media_id,
            project_class_id=class_map[c_name.lower()],
            annotation_type=it["annotation_type"],
            coordinates=it["coordinates"],
            bbox=it["bbox"],
            area=it["area"],
            is_model_generated=False,
        )
        db.add(ann)
        imported_count += 1

    await db.commit()
    return imported_count, new_classes

