"""Generate YOLO proposals with a local model and geometric boxes from clicks."""
import os
from typing import Dict, List
from apps.backend.src.modules.training.infrastructure.ml_execution import MLUnavailable, require_checkpoint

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
        weights = next((p for p in local_candidates if os.path.isfile(p)), None)
        if weights is None:
            return None
        model = YOLO(str(require_checkpoint(weights)))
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
    if dets is None:
        raise MLUnavailable("Auto-label requires a working local YOLO model and runtime.")
    return [
        {"x": x1, "y": y1, "w": max(4.0, x2 - x1), "h": max(4.0, y2 - y1), "confidence": c}
        for (x1, y1, x2, y2, c) in dets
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
