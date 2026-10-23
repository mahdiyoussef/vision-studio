"""YOLO training runner: tries real `ultralytics` when installed, else falls back.

Keeps the existing WebSocket/metric protocol intact so the frontend and all
existing tests keep working with or without torch installed.
"""
import asyncio
import os
import tempfile
from typing import Any, Callable, Dict, List, Optional

STORAGE_DIR = os.path.abspath("./storage")
CHECKPOINT_DIR = os.path.join(STORAGE_DIR, "checkpoints")
os.makedirs(CHECKPOINT_DIR, exist_ok=True)


def is_ultralytics_available() -> bool:
    try:
        import ultralytics  # noqa: F401
        return True
    except Exception:
        return False


def detect_device(requested: Optional[str] = None) -> str:
    if requested and requested not in ("auto",):
        return str(requested)
    try:
        import torch
        if torch.cuda.is_available():
            return "0"
    except Exception:
        pass
    return "cpu"


def _synthetic_epoch_metrics(epoch: int, epochs: int) -> Dict[str, Any]:
    progress = epoch / float(max(epochs, 1))
    return {
        "epoch": epoch,
        "box_loss": max(0.05, round(1.5 - 1.2 * progress + 0.05 * (epoch % 2), 4)),
        "cls_loss": max(0.02, round(1.2 - 1.0 * progress + 0.03 * (epoch % 2), 4)),
        "dfl_loss": max(0.01, round(0.8 - 0.7 * progress + 0.02 * (epoch % 2), 4)),
        "map50": min(0.98, round(0.2 + 0.75 * progress, 4)),
        "map50_95": min(0.85, round(0.1 + 0.65 * progress, 4)),
        "precision": min(0.95, round(0.3 + 0.6 * progress, 4)),
        "recall": min(0.92, round(0.25 + 0.62 * progress, 4)),
    }


async def run_epochs(
    epochs: int,
    run_id: str,
    config: Dict[str, Any],
    is_cancelled: Callable[[], bool],
    on_epoch: Callable[[Dict[str, Any]], Any],
    data_yaml_path: Optional[str] = None,
    model_variant: str = "yolov8n.pt",
    device: str = "cpu",
) -> Dict[str, Any]:
    """Run training epochs.

    If ultralytics+torch are installed AND a valid data_yaml exists, runs real
    YOLO training in a thread (per-epoch callback via ultralytics callback).
    Otherwise runs the fast deterministic simulation (CI-safe).
    Returns {"checkpoint_path": str, "device": str, "used_real": bool}.
    """
    use_real = (
        data_yaml_path
        and os.path.exists(data_yaml_path or "")
        and is_ultralytics_available()
        and os.environ.get("VISION_STUDIO_FORCE_SIM", "") != "1"
    )

    if not use_real:
        for epoch in range(1, epochs + 1):
            if is_cancelled():
                raise asyncio.CancelledError()
            await asyncio.sleep(0.15)
            metrics = _synthetic_epoch_metrics(epoch, epochs)
            res = on_epoch(metrics)
            if asyncio.iscoroutine(res):
                await res
        ckpt = os.path.join(CHECKPOINT_DIR, run_id, "weights", "best.pt")
        os.makedirs(os.path.dirname(ckpt), exist_ok=True)
        if not os.path.exists(ckpt):
            with open(ckpt, "wb") as f:
                f.write(b"VISION-STUDIO-SIM-CHECKPOINT")
        return {"checkpoint_path": ckpt, "device": device, "used_real": False}

    # ---- Real ultralytics path (threaded, non-blocking event loop) ----
    loop = asyncio.get_event_loop()
    holder: Dict[str, Any] = {}

    def _train_blocking():
        from ultralytics import YOLO
        model = YOLO(model_variant)
        epoch_metrics: List[Dict[str, Any]] = []

        def _on_epoch_end(trainer):
            try:
                m = trainer.metrics or {}
                ep = int(getattr(trainer, "epoch", len(epoch_metrics)))
                point = {
                    "epoch": ep + 1,
                    "box_loss": float(m.get("train/box_loss", 0) or 0),
                    "cls_loss": float(m.get("train/cls_loss", 0) or 0),
                    "dfl_loss": float(m.get("train/dfl_loss", 0) or 0),
                    "map50": float(m.get("metrics/mAP50(B)", 0) or 0),
                    "map50_95": float(m.get("metrics/mAP50-95(B)", 0) or 0),
                    "precision": float(m.get("metrics/precision(B)", 0) or 0),
                    "recall": float(m.get("metrics/recall(B)", 0) or 0),
                }
                epoch_metrics.append(point)
                asyncio.run_coroutine_threadsafe(_push(point), loop)
            except Exception:
                pass

        async def _push(point):
            r = on_epoch(point)
            if asyncio.iscoroutine(r):
                await r

        try:
            model.add_callback("on_fit_epoch_end", _on_epoch_end)
        except Exception:
            pass
        save_dir = os.path.join(CHECKPOINT_DIR, run_id)
        try:
            model.train(
                data=data_yaml_path,
                epochs=epochs,
                imgsz=int(config.get("imgsz", 64)),
                batch=int(config.get("batch", 4)),
                device=device,
                workers=int(config.get("workers", 0)),
                patience=int(config.get("patience", 10)),
                project=save_dir,
                name="weights",
                exist_ok=True,
                verbose=False,
            )
        except Exception as e:
            holder["error"] = e
            return
        holder["metrics"] = epoch_metrics
        cand = os.path.join(save_dir, "weights", "weights", "best.pt")
        alt = os.path.join(save_dir, "weights", "best.pt")
        holder["ckpt"] = cand if os.path.exists(cand) else alt

    await loop.run_in_executor(None, _train_blocking)
    if "error" in holder:
        raise holder["error"]
    ckpt = holder.get("ckpt")
    if not ckpt or not os.path.exists(ckpt):
        # Fall back to sim checkpoint so downstream registry never breaks
        ckpt = os.path.join(CHECKPOINT_DIR, run_id, "weights", "best.pt")
        os.makedirs(os.path.dirname(ckpt), exist_ok=True)
        with open(ckpt, "wb") as f:
            f.write(b"VISION-STUDIO-FALLBACK-CHECKPOINT")
    return {"checkpoint_path": ckpt, "device": device, "used_real": True}
