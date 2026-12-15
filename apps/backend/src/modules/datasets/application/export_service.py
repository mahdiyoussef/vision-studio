import os
import shutil
import tempfile
import zipfile
from datetime import datetime, timezone
from math import cos, sin, tau
from typing import Dict, List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload

from apps.backend.src.shared.models import Project, MediaAsset
from apps.backend.src.modules.labeling.domain.annotation_state import OBJECT_SHAPES, annotation_revision, training_media


def is_polygon_self_intersecting(points: List[List[float]]) -> bool:
    """Checks if a 2D polygon has self-intersecting line segments."""
    if len(points) < 4:
        return False

    def orientation(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def contains(a, b, c):
        return min(a[0], b[0]) <= c[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= c[1] <= max(a[1], b[1])

    def intersect(a, b, c, d):
        abc, abd = orientation(a, b, c), orientation(a, b, d)
        cda, cdb = orientation(c, d, a), orientation(c, d, b)
        return (
            (abc * abd < 0 and cda * cdb < 0)
            or (abc == 0 and contains(a, b, c)) or (abd == 0 and contains(a, b, d))
            or (cda == 0 and contains(c, d, a)) or (cdb == 0 and contains(c, d, b))
        )

    lines = []
    n = len(points)
    for i in range(n):
        p1 = points[i]
        p2 = points[(i + 1) % n]
        lines.append((p1, p2))

    for i in range(len(lines)):
        for j in range(i + 1, len(lines)):
            # Skip adjacent line segments
            if j == i + 1 or (i == 0 and j == len(lines) - 1):
                continue
            if intersect(lines[i][0], lines[i][1], lines[j][0], lines[j][1]):
                return True
    return False


async def export_coco(project_id: str, train_ratio: float, db: AsyncSession, *, training_snapshot: bool = False) -> Dict:
    stmt = (
        select(Project)
        .where(Project.id == project_id)
        .options(
            selectinload(Project.classes),
            selectinload(Project.media_assets).selectinload(MediaAsset.annotations)
        )
        .execution_options(populate_existing=True)
    )
    result = await db.execute(stmt)
    project = result.scalars().first()
    if not project:
        raise ValueError("Project not found")

    # Map categories
    categories = []
    class_id_map = {}
    classes = sorted(project.classes, key=lambda cls: cls.id) if training_snapshot else project.classes
    for idx, cls in enumerate(classes, start=1):
        class_id_map[cls.id] = idx
        categories.append({
            "id": idx,
            "name": cls.name,
            "supercategory": "none"
        })

    images = []
    coco_annotations = []
    ann_id_counter = 1

    media_list = await training_media(project.media_assets, project_id, db) if training_snapshot else project.media_assets
    if training_snapshot:
        media_list = sorted(media_list, key=lambda media: media.id)
    for img_idx, media in enumerate(media_list, start=1):
        image = {
            "id": img_idx,
            "file_name": media.filename,
            "width": media.width or 800,
            "height": media.height or 600,
            "date_captured": media.created_at.isoformat()
        }
        if training_snapshot:
            image.update(
                media_id=media.id, source_path=media.file_path, capture_group=media.capture_group,
                annotation_revision=annotation_revision(media.annotations),
            )
        images.append(image)

        annotations = sorted(media.annotations, key=lambda ann: ann.id) if training_snapshot else media.annotations
        for ann in annotations:
            if ann.annotation_type not in OBJECT_SHAPES:
                continue
            cat_id = class_id_map.get(ann.project_class_id, 1)
            bbox = ann.bbox  # {"x": float, "y": float, "w": float, "h": float}
            bbox_coco = [bbox.get("x", 0.0), bbox.get("y", 0.0), bbox.get("w", 0.0), bbox.get("h", 0.0)]

            segmentation = []
            if ann.annotation_type == "polygon" and "points" in ann.coordinates:
                flat_pts = []
                for pt in ann.coordinates["points"]:
                    flat_pts.extend([pt["x"], pt["y"]] if isinstance(pt, dict) else [pt[0], pt[1]])
                segmentation = [flat_pts]
            elif ann.annotation_type == "circle":
                x, y, width, _ = bbox_coco
                radius = width / 2
                segmentation = [[coordinate for index in range(32) for coordinate in (
                    x + radius + radius * cos(index * tau / 32), y + radius + radius * sin(index * tau / 32),
                )]]

            annotation = {
                "id": ann_id_counter,
                "image_id": img_idx,
                "category_id": cat_id,
                "segmentation": segmentation,
                "area": ann.area or (bbox.get("w", 0.0) * bbox.get("h", 0.0)),
                "bbox": bbox_coco,
                "iscrowd": 0
            }
            if training_snapshot:
                annotation["annotation_id"] = ann.id
            coco_annotations.append(annotation)
            ann_id_counter += 1

    return {
        "info": {
            "description": project.name,
            "version": "1.0",
            "year": datetime.now(timezone.utc).year,
            "date_created": datetime.now(timezone.utc).isoformat()
        },
        "licenses": [],
        "categories": categories,
        "images": images,
        "annotations": coco_annotations
    }


def format_yolo_box(class_index: int, bbox: list[float], width: int, height: int) -> str:
    x, y, w, h = bbox
    return f"{class_index} {(x + w / 2) / width:.6f} {(y + h / 2) / height:.6f} {w / width:.6f} {h / height:.6f}\n"


async def export_yolo_zip(project_id: str, train_ratio: float, db: AsyncSession, *, strict: bool = False) -> str:
    stmt = (
        select(Project)
        .where(Project.id == project_id)
        .options(
            selectinload(Project.classes),
            selectinload(Project.media_assets).selectinload(MediaAsset.annotations)
        )
    )
    result = await db.execute(stmt)
    project = result.scalars().first()
    if not project:
        raise ValueError("Project not found")

    # Map class index
    class_idx_map = {cls.id: idx for idx, cls in enumerate(project.classes)}

    temp_dir = tempfile.mkdtemp()
    try:
        dataset_dir = os.path.join(temp_dir, "dataset")
        images_train = os.path.join(dataset_dir, "images", "train")
        images_val = os.path.join(dataset_dir, "images", "val")
        labels_train = os.path.join(dataset_dir, "labels", "train")
        labels_val = os.path.join(dataset_dir, "labels", "val")

        os.makedirs(images_train, exist_ok=True)
        os.makedirs(images_val, exist_ok=True)
        os.makedirs(labels_train, exist_ok=True)
        os.makedirs(labels_val, exist_ok=True)

        media_list = await training_media(project.media_assets, project_id, db) if strict else project.media_assets
        train_count = int(len(media_list) * train_ratio)
        if strict and not 0 < train_count < len(media_list):
            raise ValueError(
                "Add at least two images eligible for training. Approve images with model suggestions before training."
            )

        for idx, media in enumerate(media_list):
            is_train = idx < train_count
            target_img_dir = images_train if is_train else images_val
            target_lbl_dir = labels_train if is_train else labels_val

            # Copy image file if exists
            filename = f"{media.id}{os.path.splitext(media.filename)[1]}" if strict else media.filename
            if os.path.isfile(media.file_path):
                shutil.copy(media.file_path, os.path.join(target_img_dir, filename))
            elif strict:
                raise ValueError(f"Cannot train because the file for {media.filename} is missing.")
            else:
                # Create stub image file for testing
                with open(os.path.join(target_img_dir, media.filename), "wb") as f:
                    f.write(b"")

            # Write YOLO txt label file
            txt_filename = os.path.splitext(filename)[0] + ".txt"
            txt_path = os.path.join(target_lbl_dir, txt_filename)

            lines = []
            img_w = media.width or 800.0
            img_h = media.height or 600.0

            for ann in media.annotations:
                if ann.annotation_type not in OBJECT_SHAPES:
                    continue
                cls_idx = class_idx_map.get(ann.project_class_id, 0)
                bbox = ann.bbox
                box = [bbox.get(key, 0.0) for key in ("x", "y", "w", "h")]
                lines.append(format_yolo_box(cls_idx, box, img_w, img_h))

            with open(txt_path, "w") as f:
                f.writelines(lines)

        # Write data.yaml
        import yaml
        yaml_content = yaml.safe_dump({
            "path": ".", "train": "images/train", "val": "images/val",
            "names": {idx: cls.name for idx, cls in enumerate(project.classes)},
        })

        with open(os.path.join(dataset_dir, "data.yaml"), "w") as f:
            f.write(yaml_content)

        # Create zip archive
        zip_path = os.path.join(temp_dir, f"{project.name.replace(' ', '_')}_YOLO.zip")
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
            for root, _, files in os.walk(dataset_dir):
                for file in files:
                    full_path = os.path.join(root, file)
                    rel_path = os.path.relpath(full_path, dataset_dir)
                    zipf.write(full_path, rel_path)

        return zip_path
    except Exception as e:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise e
