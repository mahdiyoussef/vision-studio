import os
from pathlib import Path
from typing import List, Dict, Any, Optional
import cv2
import numpy as np

from apps.backend.src.modules.media.application.image_ingestion import file_checksum


def mask_to_polygons(mask: np.ndarray, tolerance: float = 1.5) -> List[List[List[float]]]:
    """
    Converts a binary mask (H, W) into simplified polygon contours.
    Uses Douglas-Peucker algorithm (cv2.approxPolyDP) to reduce vertex count.
    
    Returns:
        List of polygons, where each polygon is a list of [x, y] coordinates.
    """
    if mask.dtype != np.uint8:
        mask = (mask > 0).astype(np.uint8) * 255

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    polygons: List[List[List[float]]] = []

    for contour in contours:
        # Ignore extremely small contours (< 10 px area)
        if cv2.contourArea(contour) < 10:
            continue

        epsilon = max(0.5, float(tolerance))
        approx = cv2.approxPolyDP(contour, epsilon, closed=True)

        # Polygon needs at least 3 vertices
        if len(approx) < 3:
            continue

        pts = [[float(pt[0][0]), float(pt[0][1])] for pt in approx]
        polygons.append(pts)

    return polygons


def _predict_with_installed_sam(
    image: np.ndarray,
    points: List[List[float]],
    labels: List[int],
    box_hint: Optional[List[float]],
):
    checkpoint = os.getenv("SAM_CHECKPOINT")
    model_type = os.getenv("SAM_MODEL_TYPE", "vit_b")
    if not checkpoint or not os.path.isfile(checkpoint):
        return None

    try:
        point_coords = np.asarray(points, dtype=np.float32) if points else None
        point_labels = np.asarray(labels, dtype=np.int32) if labels else None
        box = np.asarray(box_hint, dtype=np.float32)[None, :] if box_hint else None
        if os.getenv("SAM_ADAPTER", "sam").lower() == "sam2":
            from sam2.build_sam import build_sam2
            from sam2.sam2_image_predictor import SAM2ImagePredictor
            config = os.getenv("SAM2_CONFIG")
            model = build_sam2(config, checkpoint) if config else build_sam2(model_type, checkpoint)
            predictor = SAM2ImagePredictor(model)
            predictor.set_image(image)
            masks, scores, _ = predictor.predict(
                point_coords=point_coords,
                point_labels=point_labels,
                box=box,
                multimask_output=True,
            )
            adapter = "sam2"
        else:
            from segment_anything import SamPredictor, sam_model_registry
            if model_type not in sam_model_registry:
                raise ValueError("Unsupported SAM model type.")
            model = sam_model_registry[model_type](checkpoint=checkpoint)
            predictor = SamPredictor(model)
            predictor.set_image(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
            masks, scores, _ = predictor.predict(
                point_coords=point_coords,
                point_labels=point_labels,
                box=box,
                multimask_output=True,
            )
            adapter = "sam"
        selected = int(np.argmax(scores))
        return masks[selected].astype(np.uint8) * 255, float(scores[selected]), adapter, checkpoint
    except (ImportError, ModuleNotFoundError, FileNotFoundError, ValueError, RuntimeError, OSError):
        return None


def predict_sam(
    image_path: str,
    points: List[List[float]],
    labels: List[int],
    box_hint: Optional[List[float]] = None,
    tolerance: float = 1.5,
) -> Dict[str, Any]:
    """
    Predicts an interactive segmentation mask from positive/negative prompt points
    and/or bounding box hints.
    Degrades gracefully: uses local GrabCut/contour seeding when offline, producing
    accurate polygon coordinates for the annotation canvas.
    """
    img = cv2.imread(image_path) if os.path.isfile(image_path) else None
    if img is None:
        raise ValueError("The source image is unavailable.")

    h, w = img.shape[:2]
    mask = np.zeros((h, w), dtype=np.uint8)
    adapter = "grabcut-fallback"
    score = None
    checkpoint_digest = None
    real = _predict_with_installed_sam(img, points, labels, box_hint)
    if real is not None:
        mask, score, adapter, checkpoint = real
        try:
            if checkpoint and os.path.isfile(checkpoint):
                checkpoint_digest = file_checksum(Path(checkpoint))
        except OSError:
            pass

    # If no real adapter was available, use local GrabCut as an explicit fallback.
    if real is None and box_hint and len(box_hint) == 4:
        x1, y1, x2, y2 = [int(round(c)) for c in box_hint]
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(w, x2), min(h, y2)
        if x2 > x1 and y2 > y1:
            rect = (x1, y1, x2 - x1, y2 - y1)
            bgd_model = np.zeros((1, 65), np.float64)
            fgd_model = np.zeros((1, 65), np.float64)
            grab_mask = np.zeros((h, w), np.uint8)
            try:
                cv2.grabCut(img, grab_mask, rect, bgd_model, fgd_model, iterCount=3, mode=cv2.GC_INIT_WITH_RECT)
                mask = np.where((grab_mask == 2) | (grab_mask == 0), 0, 255).astype(np.uint8)
            except cv2.error:
                pass
    elif real is None and points:
        # Point prompt segmentation
        # Seed positive points as foreground
        fg_points = [p for p, label in zip(points, labels) if label == 1]
        bg_points = [p for p, label in zip(points, labels) if label == 0]

        if not fg_points:
            raise ValueError("Provide a positive point or a bounding box.")

        # Compute bounding region around positive points
        xs = [int(p[0]) for p in fg_points]
        ys = [int(p[1]) for p in fg_points]
        pad = 40
        min_x, max_x = max(0, min(xs) - pad), min(w, max(xs) + pad)
        min_y, max_y = max(0, min(ys) - pad), min(h, max(ys) + pad)

        rect = (min_x, min_y, max(10, max_x - min_x), max(10, max_y - min_y))
        bgd_model = np.zeros((1, 65), np.float64)
        fgd_model = np.zeros((1, 65), np.float64)
        grab_mask = np.full((h, w), cv2.GC_PR_BGD, dtype=np.uint8)
        grab_mask[min_y:max_y, min_x:max_x] = cv2.GC_PR_FGD

        for px, py in fg_points:
            ix, iy = int(round(px)), int(round(py))
            if 0 <= ix < w and 0 <= iy < h:
                cv2.circle(grab_mask, (ix, iy), 5, cv2.GC_FGD, -1)

        for px, py in bg_points:
            ix, iy = int(round(px)), int(round(py))
            if 0 <= ix < w and 0 <= iy < h:
                cv2.circle(grab_mask, (ix, iy), 5, cv2.GC_BGD, -1)

        try:
            cv2.grabCut(img, grab_mask, rect, bgd_model, fgd_model, iterCount=3, mode=cv2.GC_INIT_WITH_MASK)
            mask = np.where((grab_mask == cv2.GC_FGD) | (grab_mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
        except cv2.error:
            pass

    polygons = mask_to_polygons(mask, tolerance=tolerance)
    if not polygons:
        return {
            "polygons": [], "scores": [], "area": 0.0, "bbox": {},
            "adapter": adapter, "model_id": adapter, "checkpoint_sha256": checkpoint_digest,
        }

    # Calculate overall area & bounding box
    all_x = [pt[0] for poly in polygons for pt in poly]
    all_y = [pt[1] for poly in polygons for pt in poly]
    min_x, max_x = min(all_x), max(all_x)
    min_y, max_y = min(all_y), max(all_y)
    bbox = {
        "x": float(min_x),
        "y": float(min_y),
        "w": float(max_x - min_x),
        "h": float(max_y - min_y),
    }
    area = float(cv2.countNonZero(mask))

    return {
        "polygons": polygons,
        "scores": [score for _ in polygons] if score is not None and 0 <= score <= 1 else [],
        "mask_rle": None,
        "area": area,
        "bbox": bbox,
        "adapter": adapter,
        "model_id": os.getenv("SAM_MODEL_ID") or (f"{adapter}:{os.getenv('SAM_MODEL_TYPE', 'vit_b')}" if adapter in {"sam", "sam2"} else "grabcut-v1"),
        "checkpoint_sha256": checkpoint_digest,
        "prompt": {
            "positive_points": sum(1 for label in labels if label == 1),
            "negative_points": sum(1 for label in labels if label == 0),
            "box_hint": bool(box_hint),
            "tolerance": tolerance,
        },
    }

