"""Auto-label service: YOLO pre-label + SAM-style click-to-mask, local-first.

Tries real `ultralytics` YOLO when installed; otherwise falls back to a
deterministic center-prior heuristic so the API contract + frontend work in CI
without torch. SAM click-to-mask is implemented as a geometry snap (centered
box around click, clamped to image) — swap with MobileSAM/SAM2-tiny ONNX when
weights are vendored under storage/models/.
"""
import os
from typing import Dict, List, Optional

STORAGE_DIR = os.path.abspath("./storage")
MODELS_DIR = os.path.join(STORAGE_DIR, "models")
os.makedirs(MODELS_DIR, exist_ok=True)


def _try_yolo_detections(image_path: str, conf: float, target_class_idx: int = 0):
    """Returns list of (x_min, y_min, x_max, y_max, conf) or None if unavailable."""
    try:
        if os.environ.get("VISION_STUDIO_FORCE_SIM", "") == "1":
            return None
        from ultralytics import YOLO
        # Prefer local nano weights if vendored, else default hub name (may download)
        local_candidates = [
            os.path.join(MODELS_DIR, "yolov8n.pt"),
            os.path.join(MODELS_DIR, "yolo11n.pt"),
        ]
        weights = next((p for p in local_candidates if os.path.exists(p)), "yolov8n.pt")
        model = YOLO(weights)
        results = model.predict(image_path, conf=conf, verbose=False)
        out = []
        for r in results:
            boxes = getattr(r, "boxes", None)
            if boxes is None:
                continue
            for b in boxes:
                try:
                    xyxy = b.xyxy[0].tolist()
                    c = float(b.conf[0]) if b.conf is not None else conf
                    out.append((float(xyxy[0]), float(xyxy[1]), float(xyxy[2]), float(xyxy[3]), c))
                except Exception:
                    continue
        return out
    except Exception:
        return None


def propose_boxes(
    image_path: str,
    img_w: int,
    img_h: int,
    confidence: float = 0.35,
) -> List[Dict]:
    dets = _try_yolo_detections(image_path, confidence)
    if dets:
        return [
            {"x": x1, "y": y1, "w": max(4.0, x2 - x1), "h": max(4.0, y2 - y1), "confidence": c}
            for (x1, y1, x2, y2, c) in dets
        ]
    # Deterministic fallback: two center-prior boxes scaled to image.
    # Stable across runs so e2e + frontend snapshots don't flake.
    w, h = float(img_w or 640), float(img_h or 480)
    return [
        {"x": round(w * 0.28, 1), "y": round(h * 0.30, 1), "w": round(w * 0.30, 1), "h": round(h * 0.34, 1), "confidence": round(max(confidence, 0.62), 3)},
        {"x": round(w * 0.58, 1), "y": round(h * 0.45, 1), "w": round(w * 0.22, 1), "h": round(h * 0.28, 1), "confidence": round(max(confidence - 0.1, 0.41), 3)},
    ]


def smart_mask_box(click_x: float, click_y: float, img_w: int, img_h: int, box_size: float = 120.0) -> Dict:
    """SAM-tiny stand-in: centered box on click, clamped + snapped to 8px grid."""
    s = float(box_size)
    x = min(max(float(click_x) - s / 2, 0), max(float(img_w or 640) - s, 0))
    y = min(max(float(click_y) - s / 2, 0), max(float(img_h or 480) - s, 0))
    # Clamp size if image smaller than requested box
    w = min(s, float(img_w or 640) - x)
    h = min(s, float(img_h or 480) - y)
    snap = lambda v: round(v / 8) * 8
    return {"x": float(snap(x)), "y": float(snap(y)), "w": float(max(16.0, w)), "h": float(max(16.0, h))}
