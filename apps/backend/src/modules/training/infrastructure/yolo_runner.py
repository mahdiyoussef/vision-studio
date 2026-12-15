"""YOLO training with an explicit, artifact-free demo mode."""
import asyncio
import os
from typing import Any, Callable, Dict, Optional
from apps.backend.src.modules.training.infrastructure.ml_execution import MLUnavailable, require_checkpoint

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


def _synthetic_epoch_metrics(epoch: int, epochs: int, task: str = "detect") -> Dict[str, Any]:
    progress = epoch / float(max(epochs, 1))
    base = {
        "epoch": epoch,
        "box_loss": max(0.05, round(1.5 - 1.2 * progress + 0.05 * (epoch % 2), 4)),
        "cls_loss": max(0.02, round(1.2 - 1.0 * progress + 0.03 * (epoch % 2), 4)),
        "dfl_loss": max(0.01, round(0.8 - 0.7 * progress + 0.02 * (epoch % 2), 4)),
        "map50": min(0.98, round(0.2 + 0.75 * progress, 4)),
        "map50_95": min(0.85, round(0.1 + 0.65 * progress, 4)),
        "precision": min(0.95, round(0.3 + 0.6 * progress, 4)),
        "recall": min(0.92, round(0.25 + 0.62 * progress, 4)),
    }
    if task == "segment":
        base["mask_loss"] = max(0.01, round(0.8 - 0.6 * progress, 4))
        base["mask_map50"] = min(0.98, round(0.2 + 0.75 * progress, 4))
    return base


async def run_epochs(
    epochs: int,
    run_id: str,
    config: Dict[str, Any],
    is_cancelled: Callable[[], bool],
    on_epoch: Callable[[Dict[str, Any]], Any],
    data_yaml_path: Optional[str] = None,
    model_variant: str = "yolov8n.pt",
    device: str = "cpu",
    demo_mode: bool = False,
    artifact_directory: str | None = None,
    task_type: str = "detect",
) -> Dict[str, Any]:
    if demo_mode:
        for epoch in range(1, epochs + 1):
            if is_cancelled():
                raise asyncio.CancelledError()
            await asyncio.sleep(0.15)
            metrics = _synthetic_epoch_metrics(epoch, epochs, task_type)
            res = on_epoch(metrics)
            if asyncio.iscoroutine(res):
                await res
        return {"checkpoint_path": None, "device": "simulation"}

    if not is_ultralytics_available():
        raise MLUnavailable("Install Ultralytics and PyTorch in the backend environment, or start a demo run.")
    if not data_yaml_path or not os.path.isfile(data_yaml_path):
        raise MLUnavailable("Training data could not be prepared. Check the project images and labels.")

    # ---- Real ultralytics path (threaded, non-blocking event loop) ----
    loop = asyncio.get_event_loop()
    holder: Dict[str, Any] = {}

    def _train_blocking():
        from ultralytics import YOLO
        model = YOLO(model_variant)
        last_epoch = 0

        def _on_epoch_end(trainer):
            nonlocal last_epoch
            if is_cancelled():
                trainer.stop = True
                return
            try:
                epoch = int(trainer.epoch) + 1
                # Ultralytics invokes this callback again during final checkpoint validation.
                if epoch <= last_epoch:
                    return
                validation = trainer.metrics or {}
                losses = trainer.label_loss_items(trainer.tloss)
                point = {
                    "epoch": epoch,
                    "box_loss": float(losses.get("train/box_loss", 0) or 0),
                    "cls_loss": float(losses.get("train/cls_loss", 0) or 0),
                    "dfl_loss": float(losses.get("train/dfl_loss", 0) or 0),
                    "map50": float(validation.get("metrics/mAP50(B)", 0) or 0),
                    "map50_95": float(validation.get("metrics/mAP50-95(B)", 0) or 0),
                    "precision": float(validation.get("metrics/precision(B)", 0) or 0),
                    "recall": float(validation.get("metrics/recall(B)", 0) or 0),
                }
                if task_type == "segment":
                    point["mask_loss"] = float(losses.get("train/seg_loss", 0) or 0)
                    point["mask_map50"] = float(validation.get("metrics/mAP50(M)", 0) or 0)
                asyncio.run_coroutine_threadsafe(_push(point), loop).result()
                last_epoch = epoch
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
        save_dir = os.path.join(CHECKPOINT_DIR, run_id, artifact_directory or "")
        try:
            model.train(
                data=data_yaml_path,
                epochs=epochs,
                imgsz=int(config.get("imgsz", 64)),
                batch=int(config.get("batch", 4)),
                device=device,
                workers=int(config.get("workers", 0)),
                seed=int(config.get("seed", 0)),
                patience=int(config.get("patience", 10)),
                task=task_type,
                project=save_dir,
                name="weights",
                exist_ok=True,
                verbose=False,
            )
        except Exception as e:
            holder["error"] = e
            return
        cand = os.path.join(save_dir, "weights", "weights", "best.pt")
        alt = os.path.join(save_dir, "weights", "best.pt")
        holder["ckpt"] = cand if os.path.exists(cand) else alt

    await loop.run_in_executor(None, _train_blocking)
    if "error" in holder:
        raise holder["error"]
    if is_cancelled():
        raise asyncio.CancelledError()
    ckpt = holder.get("ckpt")
    require_checkpoint(ckpt)
    return {"checkpoint_path": ckpt, "device": device}
