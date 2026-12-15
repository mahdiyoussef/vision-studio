"""Annotation Quality Linter Service.

Scans project annotations to detect defects:
- TINY_BOX: Too small bounding boxes (degenerate labels)
- TRUNCATED_BOX: Border-clipped objects that may be truncated
- DUPLICATE_BOX: High IoU overlapping annotations of the same class
- ASPECT_RATIO_OUTLIER: Extreme aspect ratio anomalies (>10:1 or <1:10)
- INVALID_POLYGON: Polygons with < 3 points or self-intersections
- EMPTY_COORDINATES: Negative dimensions or missing coords
"""
import asyncio
import hashlib
import json
import math
from collections import defaultdict
from typing import List, Dict, Any, Tuple
from PIL import Image, ImageOps
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete

from apps.backend.src.shared.models import Annotation, MediaAsset, LintFlagRecord, MediaGeoReference, Project
from apps.backend.src.modules.labeling.domain.annotation_state import OBJECT_SHAPES
from apps.backend.src.modules.datasets.application.export_service import is_polygon_self_intersecting

RULE_VERSION = 3


def compute_box_iou(b1: Dict[str, float], b2: Dict[str, float]) -> float:
    """Compute Intersection over Union between two boxes (normalized or absolute)."""
    x1_min, y1_min = b1["x"], b1["y"]
    x1_max, y1_max = b1["x"] + b1["w"], b1["y"] + b1["h"]

    x2_min, y2_min = b2["x"], b2["y"]
    x2_max, y2_max = b2["x"] + b2["w"], b2["y"] + b2["h"]

    inter_x_min = max(x1_min, x2_min)
    inter_y_min = max(y1_min, y2_min)
    inter_x_max = min(x1_max, x2_max)
    inter_y_max = min(y1_max, y2_max)

    inter_w = max(0.0, inter_x_max - inter_x_min)
    inter_h = max(0.0, inter_y_max - inter_y_min)
    inter_area = inter_w * inter_h

    area1 = b1["w"] * b1["h"]
    area2 = b2["w"] * b2["h"]
    union_area = area1 + area2 - inter_area

    if union_area <= 0.0:
        return 0.0
    return inter_area / union_area


def lint_single_annotation(ann: Annotation, media: MediaAsset | None = None) -> List[Tuple[str, str, str]]:
    """Returns list of (rule, severity, message) tuples for an annotation."""
    flags: List[Tuple[str, str, str]] = []
    bbox = ann.bbox or {}
    w = bbox.get("w", 0.0)
    h = bbox.get("h", 0.0)
    x = bbox.get("x", 0.0)
    y = bbox.get("y", 0.0)
    area_shape = ann.annotation_type in OBJECT_SHAPES

    # 1. EMPTY / DEGENERATE COORDINATES
    if not all(math.isfinite(value) for value in (x, y, w, h)) or w < 0 or h < 0 or (area_shape and (w == 0 or h == 0)):
        flags.append((
            "EMPTY_COORDINATES",
            "error",
            f"Annotation has non-positive width ({w}) or height ({h})."
        ))
        return flags

    if x < 0 or y < 0 or (media and media.width and media.height and (x + w > media.width or y + h > media.height)):
        flags.append(("OUT_OF_BOUNDS", "error", "Some of the annotation lies outside the image."))
    if not area_shape:
        return flags

    # 2. TINY BOX
    # Normalized coords (< 0.01) or pixel coords (< 16px)
    is_normalized = max(x + w, y + h) <= 1.05
    if (is_normalized and (w < 0.01 or h < 0.01)) or (not is_normalized and (w < 16 or h < 16)):
        flags.append((
            "TINY_BOX",
            "warning",
            f"Box is unusually small (w={w:.3f}, h={h:.3f}); may be annotation noise."
        ))

    # 3. TRUNCATED BOX (border contact)
    if is_normalized:
        touches_left = x <= 0.005
        touches_top = y <= 0.005
        touches_right = (x + w) >= 0.995
        touches_bottom = (y + h) >= 0.995
        if (touches_left or touches_top or touches_right or touches_bottom) and (w * h > 0.05):
            borders = []
            if touches_left:
                borders.append("left")
            if touches_top:
                borders.append("top")
            if touches_right:
                borders.append("right")
            if touches_bottom:
                borders.append("bottom")
            flags.append((
                "TRUNCATED_BOX",
                "info",
                f"Box touches image border ({', '.join(borders)}); object might be clipped."
            ))

    # 4. ASPECT RATIO OUTLIER
    aspect_ratio = w / h
    if aspect_ratio > 10.0 or aspect_ratio < 0.1:
        flags.append((
            "ASPECT_RATIO_OUTLIER",
            "warning",
            f"Extreme aspect ratio {aspect_ratio:.2f}:1 (w={w:.2f}, h={h:.2f})."
        ))

    # 5. INVALID POLYGON
    if ann.annotation_type == "polygon":
        try:
            points = [tuple(point) if not isinstance(point, dict) else (point["x"], point["y"])
                      for point in (ann.coordinates or {}).get("points", [])]
            invalid = (len(points) < 3 or len(set(points)) != len(points) or
                       any(len(point) != 2 or not all(math.isfinite(value) for value in point) for point in points) or
                       is_polygon_self_intersecting(points))
        except (TypeError, KeyError, ValueError):
            invalid = True
        if invalid:
            flags.append(("INVALID_POLYGON", "error", "Polygon vertices are invalid or cross one another."))

    return flags


def _near_duplicates(media_list: list[MediaAsset]) -> list[dict]:
    candidates = defaultdict(list)
    pairs = []
    for current in media_list:
        try:
            with Image.open(current.file_path) as source:
                image = ImageOps.exif_transpose(source)
                luminance = list(image.convert("L").resize((9, 8)).getdata())
                color = image.convert("RGB").resize((1, 1)).getpixel((0, 0))
        except (OSError, ValueError, Image.DecompressionBombError):
            continue
        signature = sum(
            int(luminance[y * 9 + x] > luminance[y * 9 + x + 1]) << (y * 8 + x)
            for y in range(8) for x in range(8)
        )
        keys = [(chunk, (signature >> (13 * chunk)) & 8191) for chunk in range(5)]
        related = {row[0].id: row for key in keys for row in candidates[key]}
        for other, first_signature, first_color in related.values():
            distance = (signature ^ first_signature).bit_count()
            if distance <= 4 and max(abs(left - right) for left, right in zip(color, first_color, strict=True)) <= 24:
                pairs.append({
                    "first_media_id": other.id, "first_filename": other.filename,
                    "second_media_id": current.id, "second_filename": current.filename, "distance": distance,
                })
                if len(pairs) == 200:
                    return pairs
        for key in keys:
            candidates[key].append((current, signature, color))
    return pairs


def _geometry_signature(rule, annotations):
    data = [(ann.id, ann.project_class_id, ann.annotation_type, ann.bbox, ann.coordinates) for ann in annotations]
    return hashlib.sha256(json.dumps([RULE_VERSION, rule, data], sort_keys=True).encode()).hexdigest()


async def run_project_linter(project_id: str, db: AsyncSession) -> Dict[str, Any]:
    project = await db.get(Project, project_id)
    task_type = project.task_type if project else "detection"
    media_list = (await db.scalars(
        select(MediaAsset).where(MediaAsset.project_id == project_id).order_by(MediaAsset.id),
    )).all()
    geo_refs = set((await db.scalars(
        select(MediaGeoReference.media_id).join(MediaAsset, MediaAsset.id == MediaGeoReference.media_id)
        .where(MediaAsset.project_id == project_id)
    )).all())
    geo_metadata = dict((await db.execute(
        select(MediaGeoReference.media_id, MediaGeoReference.source_metadata)
        .join(MediaAsset, MediaAsset.id == MediaGeoReference.media_id)
        .where(MediaAsset.project_id == project_id)
    )).all())
    similar = await asyncio.to_thread(_near_duplicates, media_list)
    dismissed = set(await db.scalars(
        select(LintFlagRecord.issue_signature).where(
            LintFlagRecord.project_id == project_id, LintFlagRecord.dismissed.is_(True),
            LintFlagRecord.rule_version == RULE_VERSION,
        ),
    ))
    await db.execute(delete(LintFlagRecord).where(
        LintFlagRecord.project_id == project_id, LintFlagRecord.dismissed.is_(False),
    ))

    flags = []
    dismissed_count = 0

    def record(ann: Annotation, rule: str, severity: str, message: str, matching: Annotation | None = None):
        nonlocal dismissed_count
        signature = _geometry_signature(rule, (ann, matching) if matching else (ann,))
        if signature in dismissed:
            dismissed_count += 1
            return
        flag = LintFlagRecord(
            project_id=project_id, media_id=ann.media_id, annotation_id=ann.id, rule=rule,
            severity=severity, message=message, rule_version=RULE_VERSION, issue_signature=signature,
        )
        db.add(flag)
        flags.append(flag)

    for media in media_list:
        annotations = sorted(media.annotations, key=lambda ann: ann.id)
        if media.id in geo_refs:
            metadata = geo_metadata.get(media.id) or {}
            crs = metadata.get("crs") or metadata.get("srs") or metadata.get("epsg")
            if not crs:
                record_for_media = next((ann for ann in annotations), None)
                if record_for_media:
                    record(record_for_media, "GEOAI_CRS_UNDECLARED", "warning",
                           "Georeferenced image does not declare a CRS. Spatial splits and raster inference may compare incompatible coordinates.")
        for i, ann in enumerate(annotations):
            for rule, severity, message in lint_single_annotation(ann, media):
                record(ann, rule, severity, message)
            if task_type == "segmentation" and ann.annotation_type not in {"polygon", "circle"}:
                record(ann, "SEGMENTATION_NON_MASK_GEOMETRY", "warning",
                       f"{ann.annotation_type} geometry is not an instance mask; use polygon or circle geometry for segmentation.")
            if ann.annotation_type not in OBJECT_SHAPES:
                continue
            for other in annotations[i + 1:]:
                if other.annotation_type not in OBJECT_SHAPES or ann.project_class_id != other.project_class_id or not ann.bbox or not other.bbox:
                    continue
                if not all(key in ann.bbox and key in other.bbox for key in ("x", "y", "w", "h")):
                    continue
                overlap = compute_box_iou(ann.bbox, other.bbox)
                if overlap >= 0.90:
                    record(ann, "DUPLICATE_BOX", "error", f"Duplicate annotation with IoU={overlap:.2f}.", other)
    await db.commit()
    return {
        "project_id": project_id, "total_annotations_scanned": sum(len(media.annotations) for media in media_list),
        "total_flags": len(flags), "flags": flags, "similar_images": similar, "dismissed_count": dismissed_count,
    }
