"""SAHI: Slicing Aided Hyper Inference Engine.

Handles high-resolution images & small-object detection:
- Generates overlapping image slices/tiles based on configurable window & overlap ratios
- Maps tile-local detections back to original full image coordinates
- Performs Non-Maximum Suppression (NMS) across tile boundaries to eliminate duplicate detections
"""
from typing import List, Dict, Any, Tuple
import numpy as np


def generate_slices(
    image_width: int,
    image_height: int,
    slice_width: int = 640,
    slice_height: int = 640,
    overlap_width_ratio: float = 0.2,
    overlap_height_ratio: float = 0.2,
) -> List[Tuple[int, int, int, int]]:
    """Generates bounding boxes for tiles: (x_min, y_min, x_max, y_max) in pixel coords."""
    step_x = int(slice_width * (1.0 - overlap_width_ratio))
    step_y = int(slice_height * (1.0 - overlap_height_ratio))

    step_x = max(1, step_x)
    step_y = max(1, step_y)

    slices: List[Tuple[int, int, int, int]] = []

    y = 0
    while y < image_height:
        x = 0
        while x < image_width:
            x_max = min(x + slice_width, image_width)
            y_max = min(y + slice_height, image_height)
            x_min = max(0, x_max - slice_width) if x_max == image_width else x
            y_min = max(0, y_max - slice_height) if y_max == image_height else y

            slices.append((x_min, y_min, x_max, y_max))

            if x_max >= image_width:
                break
            x += step_x

        if y_max >= image_height:
            break
        y += step_y

    return list(dict.fromkeys(slices))  # remove duplicates while preserving order


def map_slice_box_to_global(
    box: Dict[str, float],
    slice_coord: Tuple[int, int, int, int],
    image_width: int,
    image_height: int,
) -> Dict[str, float]:
    """Converts a detection box inside a slice (normalized to slice) to full-image normalized coordinates."""
    x_min, y_min, x_max, y_max = slice_coord
    slice_w = x_max - x_min
    slice_h = y_max - y_min

    # Absolute coords inside slice
    abs_bx = box["x"] * slice_w
    abs_by = box["y"] * slice_h
    abs_bw = box["w"] * slice_w
    abs_bh = box["h"] * slice_h

    # Global pixel coords
    glob_x = x_min + abs_bx
    glob_y = y_min + abs_by

    # Normalized to full image
    return {
        "x": round(glob_x / image_width, 4),
        "y": round(glob_y / image_height, 4),
        "w": round(abs_bw / image_width, 4),
        "h": round(abs_bh / image_height, 4),
    }


def nms_detections(detections: List[Dict[str, Any]], iou_threshold: float = 0.5) -> List[Dict[str, Any]]:
    """Applies Non-Maximum Suppression to detections grouped by class."""
    if not detections:
        return []

    from apps.backend.src.modules.labeling.domain.annotation_linter import compute_box_iou

    # Group by class
    by_class: Dict[str, List[Dict[str, Any]]] = {}
    for d in detections:
        by_class.setdefault(d.get("class_name", "object"), []).append(d)

    kept: List[Dict[str, Any]] = []

    for cls_name, cls_dets in by_class.items():
        # Sort by confidence descending
        sorted_dets = sorted(cls_dets, key=lambda d: d.get("confidence", 1.0), reverse=True)
        while sorted_dets:
            best = sorted_dets.pop(0)
            kept.append(best)
            # Remove any overlapping detection above threshold
            sorted_dets = [
                d for d in sorted_dets
                if compute_box_iou(best.get("bbox", {}), d.get("bbox", {})) < iou_threshold
            ]

    return kept

