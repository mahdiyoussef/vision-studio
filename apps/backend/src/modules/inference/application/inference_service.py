"""Run real YOLO predictions or explicitly requested demo predictions."""
import hashlib
import hmac
import json
import math
import secrets
from threading import Lock
import time
from typing import Dict, List, Optional
from PIL import Image

from apps.backend.src.modules.training.infrastructure.ml_execution import MLUnavailable, require_checkpoint

def hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def generate_api_key() -> tuple[str, str, str]:
    raw = "vs_" + secrets.token_urlsafe(32)
    return raw, hash_key(raw), raw[:8]


_MODEL_CACHE: Dict[tuple, object] = {}
_PREDICTION_LOCK = Lock()


def _load_yolo(checkpoint_path: Optional[str]):
    checkpoint = require_checkpoint(checkpoint_path)
    stat = checkpoint.stat()
    key = (str(checkpoint.resolve()), stat.st_mtime_ns, stat.st_size)
    if key in _MODEL_CACHE:
        return _MODEL_CACHE[key]
    try:
        from ultralytics import YOLO
        model = YOLO(str(checkpoint))
    except Exception as error:
        raise MLUnavailable("Could not load the model. Check the checkpoint and install Ultralytics and PyTorch.") from error
    if len(_MODEL_CACHE) >= 2:
        _MODEL_CACHE.pop(next(iter(_MODEL_CACHE)), None)
    _MODEL_CACHE[key] = model
    return model


def run_image_inference(
    image_path: str | Image.Image,
    checkpoint_path: Optional[str],
    class_map: Dict[str, str],
    default_class_id: Optional[str],
    conf_floor: float = 0.05,
    *,
    demo_mode: bool = False,
) -> tuple[List[Dict], float]:
    t0 = time.perf_counter()
    if not demo_mode:
        try:
            with _PREDICTION_LOCK:
                model = _load_yolo(checkpoint_path)
                results = model.predict(image_path, verbose=False)
            dets = []
            for r in results:
                names = getattr(r, "names", {}) or {}
                boxes = getattr(r, "boxes", None)
                if boxes is None:
                    continue
                for b in boxes:
                    try:
                        x1, y1, x2, y2 = map(float, b.xyxy[0].tolist())
                        c = float(b.conf[0]) if b.conf is not None else 0.5
                        cls_idx = int(b.cls[0]) if b.cls is not None else 0
                        cls_name = str(names.get(cls_idx, f"class_{cls_idx}"))
                        # map predicted name -> project class id if names match
                        class_id = next((cid for cid, nm in class_map.items() if nm == cls_name), "")
                        if not conf_floor <= c <= 1 or not all(math.isfinite(value) for value in (x1, y1, x2, y2)):
                            continue
                        if x2 <= x1 or y2 <= y1:
                            continue
                        dets.append({
                            "bbox": {"x": x1, "y": y1, "w": x2 - x1, "h": y2 - y1},
                            "confidence": round(c, 3),
                            "class_id": class_id,
                            "class_name": cls_name,
                        })
                    except Exception:
                        continue
            return dets, (time.perf_counter() - t0) * 1000.0
        except MLUnavailable:
            raise
        except Exception as error:
            raise MLUnavailable("The selected model could not run inference on this image.") from error
    # Explicit demo: deterministic pseudo-detections derived from image dimensions.
    try:
        with Image.open(image_path) as im:
            w, h = im.size
    except OSError as error:
        raise MLUnavailable("The demo needs a readable image.") from error
    first_name = next(iter(class_map.values()), "object") if class_map else "object"
    first_id = next(iter(class_map.keys()), default_class_id or "")
    dets = [{
        "bbox": {"x": round(w*0.30,1), "y": round(h*0.32,1), "w": round(w*0.28,1), "h": round(h*0.30,1)},
        "confidence": 0.74,
        "class_id": first_id,
        "class_name": first_name,
    }]
    return dets, (time.perf_counter() - t0) * 1000.0


def run_sliced_inference(image_path, checkpoint, class_map, default_id, slice_width, slice_height, overlap):
    from apps.backend.src.modules.inference.infrastructure.sahi_service import generate_slices, nms_detections

    started = time.perf_counter()
    try:
        with Image.open(image_path) as source:
            width, height = source.size
            steps_x = max(1, int(slice_width * (1 - overlap)))
            steps_y = max(1, int(slice_height * (1 - overlap)))
            if math.ceil(width / steps_x) * math.ceil(height / steps_y) > 400:
                raise MLUnavailable("This image needs too many tiles. Increase the tile dimensions.")
            image = source.convert("RGB")
    except OSError as error:
        raise MLUnavailable("Could not read this image for tiled inference.") from error
    detections, _ = run_image_inference(image, checkpoint, class_map, default_id)
    for coords in generate_slices(width, height, slice_width, slice_height, overlap, overlap):
        x, y, right, bottom = coords
        if (x, y, right, bottom) == (0, 0, width, height):
            continue
        tile_detections, _ = run_image_inference(image.crop(coords), checkpoint, class_map, default_id)
        for detection in tile_detections:
            bbox = detection["bbox"]
            detections.append({**detection, "bbox": {**bbox, "x": bbox["x"] + x, "y": bbox["y"] + y}})
    return nms_detections(detections), (time.perf_counter() - started) * 1000


# Receipts are tied to this backend process and deliberately expire.
_RECEIPT_KEY = secrets.token_bytes(32)
_RECEIPT_TTL = 15 * 60


def sign_predictions(media_id: str, detections: list[dict], issued: int | None = None) -> str:
    issued = int(time.time()) if issued is None else issued
    payload = json.dumps([media_id, issued, detections], sort_keys=True, separators=(",", ":"))
    signature = hmac.new(_RECEIPT_KEY, payload.encode(), hashlib.sha256).hexdigest()
    return f"{issued}.{signature}"


def verify_predictions(media_id: str, detections: list[dict], receipt: str) -> bool:
    try:
        issued = int(receipt.split(".", 1)[0])
        age = int(time.time()) - issued
        return 0 <= age <= _RECEIPT_TTL and hmac.compare_digest(
            sign_predictions(media_id, detections, issued), receipt,
        )
    except (TypeError, ValueError):
        return False
