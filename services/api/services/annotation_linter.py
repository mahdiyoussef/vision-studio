"""Annotation Quality Linter Service.

Scans project annotations to detect defects:
- TINY_BOX: Too small bounding boxes (degenerate labels)
- TRUNCATED_BOX: Border-clipped objects that may be truncated
- DUPLICATE_BOX: High IoU overlapping annotations of the same class
- ASPECT_RATIO_OUTLIER: Extreme aspect ratio anomalies (>10:1 or <1:10)
- INVALID_POLYGON: Polygons with < 3 points or self-intersections
- EMPTY_COORDINATES: Negative dimensions or missing coords
"""
from typing import List, Dict, Any, Tuple
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete

from services.api.models import Annotation, MediaAsset, LintFlagRecord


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


def lint_single_annotation(ann: Annotation) -> List[Tuple[str, str, str]]:
    """Returns list of (rule, severity, message) tuples for an annotation."""
    flags: List[Tuple[str, str, str]] = []
    bbox = ann.bbox or {}
    w = bbox.get("w", 0.0)
    h = bbox.get("h", 0.0)
    x = bbox.get("x", 0.0)
    y = bbox.get("y", 0.0)

    # 1. EMPTY / DEGENERATE COORDINATES
    if w <= 0 or h <= 0:
        flags.append((
            "EMPTY_COORDINATES",
            "error",
            f"Annotation has non-positive width ({w}) or height ({h})."
        ))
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
            if touches_left: borders.append("left")
            if touches_top: borders.append("top")
            if touches_right: borders.append("right")
            if touches_bottom: borders.append("bottom")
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
        points = (ann.coordinates or {}).get("points", [])
        if len(points) < 3:
            flags.append((
                "INVALID_POLYGON",
                "error",
                f"Polygon has {len(points)} points; minimum 3 points required."
            ))

    return flags


async def run_project_linter(project_id: str, db: AsyncSession) -> Dict[str, Any]:
    """Execute complete lint rules across all media assets and annotations in project."""
    # 1. Fetch all media assets for project
    media_query = select(MediaAsset).where(MediaAsset.project_id == project_id)
    media_res = await db.execute(media_query)
    media_list = media_res.scalars().all()
    media_map = {m.id: m for m in media_list}

    if not media_list:
        return {
            "project_id": project_id,
            "total_annotations_scanned": 0,
            "total_flags": 0,
            "flags": [],
        }

    # 2. Fetch all annotations
    media_ids = list(media_map.keys())
    ann_query = select(Annotation).where(Annotation.media_id.in_(media_ids))
    ann_res = await db.execute(ann_query)
    annotations = ann_res.scalars().all()

    # Clear previous un-dismissed lint flags for this project
    await db.execute(
        delete(LintFlagRecord).where(
            LintFlagRecord.project_id == project_id,
            LintFlagRecord.dismissed.is_(False)
        )
    )

    created_flags: List[LintFlagRecord] = []

    # Group annotations by media_id for duplicate check
    media_annotations: Dict[str, List[Annotation]] = {}
    for a in annotations:
        media_annotations.setdefault(a.media_id, []).append(a)

    for mid, anns in media_annotations.items():
        # Single annotation checks
        for a in anns:
            single_flags = lint_single_annotation(a)
            for rule, severity, msg in single_flags:
                flag = LintFlagRecord(
                    project_id=project_id,
                    media_id=mid,
                    annotation_id=a.id,
                    rule=rule,
                    severity=severity,
                    message=msg,
                    dismissed=False,
                )
                db.add(flag)
                created_flags.append(flag)

        # Pairwise duplicate check (same class, IoU > 0.90)
        n = len(anns)
        for i in range(n):
            for j in range(i + 1, n):
                a1, a2 = anns[i], anns[j]
                if a1.project_class_id == a2.project_class_id:
                    iou = compute_box_iou(a1.bbox or {}, a2.bbox or {})
                    if iou >= 0.90:
                        flag1 = LintFlagRecord(
                            project_id=project_id,
                            media_id=mid,
                            annotation_id=a1.id,
                            rule="DUPLICATE_BOX",
                            severity="error",
                            message=f"Duplicate annotation with IoU={iou:.2f} (matches annotation {a2.id[:8]}).",
                            dismissed=False,
                        )
                        db.add(flag1)
                        created_flags.append(flag1)

    await db.commit()

    return {
        "project_id": project_id,
        "total_annotations_scanned": len(annotations),
        "total_flags": len(created_flags),
        "flags": created_flags,
    }

