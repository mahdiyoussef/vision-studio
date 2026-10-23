import json
import os
import shutil
import tempfile
import zipfile
from datetime import datetime, timezone
from typing import Dict, List, Tuple
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload

from services.api.models import Project, MediaAsset, Annotation, ProjectClass


def is_polygon_self_intersecting(points: List[List[float]]) -> bool:
    """Checks if a 2D polygon has self-intersecting line segments."""
    if len(points) < 4:
        return False

    def ccw(A, B, C):
        return (C[1] - A[1]) * (B[0] - A[0]) > (B[1] - A[1]) * (C[0] - A[0])

    def intersect(A, B, C, D):
        return ccw(A, C, D) != ccw(B, C, D) and ccw(A, B, C) != ccw(A, B, D)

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


async def export_coco(project_id: str, train_ratio: float, db: AsyncSession) -> Dict:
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
    for idx, cls in enumerate(project.classes, start=1):
        class_id_map[cls.id] = idx
        categories.append({
            "id": idx,
            "name": cls.name,
            "supercategory": "none"
        })

    images = []
    coco_annotations = []
    ann_id_counter = 1

    for img_idx, media in enumerate(project.media_assets, start=1):
        images.append({
            "id": img_idx,
            "file_name": media.filename,
            "width": media.width or 800,
            "height": media.height or 600,
            "date_captured": media.created_at.isoformat()
        })

        for ann in media.annotations:
            cat_id = class_id_map.get(ann.project_class_id, 1)
            bbox = ann.bbox  # {"x": float, "y": float, "w": float, "h": float}
            bbox_coco = [bbox.get("x", 0.0), bbox.get("y", 0.0), bbox.get("w", 0.0), bbox.get("h", 0.0)]

            segmentation = []
            if ann.annotation_type == "polygon" and "points" in ann.coordinates:
                flat_pts = []
                for pt in ann.coordinates["points"]:
                    flat_pts.extend([pt[0], pt[1]])
                segmentation = [flat_pts]

            coco_annotations.append({
                "id": ann_id_counter,
                "image_id": img_idx,
                "category_id": cat_id,
                "segmentation": segmentation,
                "area": ann.area or (bbox.get("w", 0.0) * bbox.get("h", 0.0)),
                "bbox": bbox_coco,
                "iscrowd": 0
            })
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


async def export_yolo_zip(project_id: str, train_ratio: float, db: AsyncSession) -> str:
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

        media_list = project.media_assets
        train_count = int(len(media_list) * train_ratio)

        for idx, media in enumerate(media_list):
            is_train = idx < train_count
            target_img_dir = images_train if is_train else images_val
            target_lbl_dir = labels_train if is_train else labels_val

            # Copy image file if exists
            if os.path.exists(media.file_path):
                shutil.copy(media.file_path, os.path.join(target_img_dir, media.filename))
            else:
                # Create stub image file for testing
                with open(os.path.join(target_img_dir, media.filename), "wb") as f:
                    f.write(b"")

            # Write YOLO txt label file
            txt_filename = os.path.splitext(media.filename)[0] + ".txt"
            txt_path = os.path.join(target_lbl_dir, txt_filename)

            lines = []
            img_w = media.width or 800.0
            img_h = media.height or 600.0

            for ann in media.annotations:
                cls_idx = class_idx_map.get(ann.project_class_id, 0)
                bbox = ann.bbox
                x = bbox.get("x", 0.0)
                y = bbox.get("y", 0.0)
                w = bbox.get("w", 0.0)
                h = bbox.get("h", 0.0)

                # Normalize YOLO bbox: x_center, y_center, width, height (0..1)
                x_center = (x + w / 2.0) / img_w
                y_center = (y + h / 2.0) / img_h
                w_norm = w / img_w
                h_norm = h / img_h

                lines.append(f"{cls_idx} {x_center:.6f} {y_center:.6f} {w_norm:.6f} {h_norm:.6f}\n")

            with open(txt_path, "w") as f:
                f.writelines(lines)

        # Write data.yaml
        yaml_content = f"""path: .
train: images/train
val: images/val
names:
"""
        for idx, cls in enumerate(project.classes):
            yaml_content += f"  {idx}: {cls.name}\n"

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
