"""Geometry rules for annotation quality checks."""

import hashlib
import json
import math
from typing import Any, Dict, List, Tuple

from apps.backend.src.modules.labeling.domain.annotation_state import OBJECT_SHAPES
from apps.backend.src.modules.labeling.domain.polygon_geometry import is_polygon_self_intersecting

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


def lint_single_annotation(ann: Any, media: Any = None) -> List[Tuple[str, str, str]]:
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


def geometry_signature(rule, annotations):
    data = [(ann.id, ann.project_class_id, ann.annotation_type, ann.bbox, ann.coordinates) for ann in annotations]
    return hashlib.sha256(json.dumps([RULE_VERSION, rule, data], sort_keys=True).encode()).hexdigest()
