import asyncio
import os
import yaml
from typing import Dict, Any, List, Optional, Set
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm.attributes import flag_modified

from services.api.database import async_session_maker
from services.api.models import TrainingRun

# Schema definition for allowed Ultralytics hyperparameter keys and expected types
ALLOWED_YAML_KEYS = {
    "epochs": (int,),
    "batch": (int,),
    "imgsz": (int,),
    "optimizer": (str,),
    "lr0": (float, int),
    "lrf": (float, int),
    "momentum": (float, int),
    "weight_decay": (float, int),
    "model_variant": (str,),
    "device": (str, int),
    "seed": (int,),
    "workers": (int,),
    "patience": (int,),
    "conf": (float, int),
    "iou": (float, int),
}

PRESET_CONFIGS = {
    "nano-fast": {"epochs": 5, "batch": 8, "imgsz": 416, "workers": 2, "patience": 10},
    "small-accurate": {"epochs": 20, "batch": 8, "imgsz": 640, "workers": 4, "patience": 20},
    "cpu-debug": {"epochs": 1, "batch": 4, "imgsz": 320, "workers": 0, "patience": 5},
}

# Registry for active training tasks and cancellation tokens
# run_id -> cancellation_event
CANCEL_EVENTS: Dict[str, asyncio.Event] = {}
# run_id -> set of asyncio.Queue for WebSockets
METRIC_QUEUES: Dict[str, Set[asyncio.Queue]] = {}


def validate_training_yaml(yaml_str: str) -> Dict[str, Any]:
    """
    Parses and validates training YAML configuration.
    Raises ValueError for syntax errors, unknown keys, or invalid types.
    """
    try:
        parsed = yaml.safe_load(yaml_str)
    except Exception as e:
        raise ValueError(f"YAML Syntax Error: {str(e)}")

    if not isinstance(parsed, dict):
        raise ValueError("YAML root must be a key-value object")

    for key, val in parsed.items():
        if key not in ALLOWED_YAML_KEYS:
            raise ValueError(f"Unknown configuration key '{key}'. Allowed keys: {list(ALLOWED_YAML_KEYS.keys())}")

        expected_types = ALLOWED_YAML_KEYS[key]
        if not isinstance(val, expected_types):
            type_names = " or ".join([t.__name__ for t in expected_types])
            raise ValueError(f"Invalid type for '{key}': expected {type_names}, got {type(val).__name__}")

    return parsed


async def register_metric_queue(run_id: str) -> asyncio.Queue:
    queue = asyncio.Queue()
    if run_id not in METRIC_QUEUES:
        METRIC_QUEUES[run_id] = set()
    METRIC_QUEUES[run_id].add(queue)
    return queue


def unregister_metric_queue(run_id: str, queue: asyncio.Queue):
    if run_id in METRIC_QUEUES:
        METRIC_QUEUES[run_id].discard(queue)
        if len(METRIC_QUEUES[run_id]) == 0:
            del METRIC_QUEUES[run_id]


async def broadcast_metric(run_id: str, metric_data: Dict[str, Any]):
    if run_id in METRIC_QUEUES:
        for q in list(METRIC_QUEUES[run_id]):
            await q.put(metric_data)


def cancel_training_run(run_id: str) -> bool:
    if run_id in CANCEL_EVENTS:
        CANCEL_EVENTS[run_id].set()
        return True
    return False


async def run_training_job_background(run_id: str):
    """
    Background worker that runs YOLO training job, streams metrics per epoch,
    and updates database state (queued -> running -> completed/failed/cancelled).

    Uses services.yolo_runner: real ultralytics when installed + dataset
    materialized, otherwise deterministic simulation (CI-safe). Always writes
    a checkpoint file so the registry never points at a missing path.
    """
    cancel_event = asyncio.Event()
    CANCEL_EVENTS[run_id] = cancel_event

    async with async_session_maker() as db:
        stmt = select(TrainingRun).where(TrainingRun.id == run_id)
        res = await db.execute(stmt)
        run = res.scalars().first()
        if not run:
            return

        # State transition: queued -> running
        run.status = "running"
        await db.commit()

        data_yaml_path = None
        tmp_dir = None
        try:
            from services.api.services.yolo_runner import run_epochs, detect_device
            config = validate_training_yaml(run.config_yaml)
            epochs = int(config.get("epochs", 5))
            device = detect_device(config.get("device", "auto"))

            # Materialize training dataset from current project export.
            # Prefer pinned dataset_version manifest; else live export.
            try:
                from services.api.services.export_service import export_yolo_zip
                import tempfile, zipfile
                tmp_dir = tempfile.mkdtemp(prefix=f"vs-train-{run_id}-")
                # export_yolo_zip returns a zip path in its own temp dir;
                # call it then unzip into our tmp_dir for a stable data.yaml
                zip_path = await export_yolo_zip(run.project_id, 0.8, db)
                with zipfile.ZipFile(zip_path, "r") as zf:
                    zf.extractall(tmp_dir)
                cand = os.path.join(tmp_dir, "dataset", "data.yaml")
                alt = os.path.join(tmp_dir, "data.yaml")
                data_yaml_path = cand if os.path.exists(cand) else (alt if os.path.exists(alt) else None)
            except Exception:
                data_yaml_path = None

            metrics_history = []

            async def _on_epoch(point: dict):
                metrics_history.append(point)
                run.metrics_history = list(metrics_history)
                flag_modified(run, "metrics_history")
                await db.commit()
                await broadcast_metric(run_id, {"type": "metric", "data": point})

            def _is_cancelled() -> bool:
                return cancel_event.is_set()

            if cancel_event.is_set():
                run.status = "cancelled"
                await db.commit()
                await broadcast_metric(run_id, {"type": "status", "status": "cancelled"})
                return

            try:
                result = await run_epochs(
                    epochs=epochs,
                    run_id=run_id,
                    config=config,
                    is_cancelled=_is_cancelled,
                    on_epoch=_on_epoch,
                    data_yaml_path=data_yaml_path,
                    model_variant=run.model_variant or "yolov8n.pt",
                    device=device,
                )
            except asyncio.CancelledError:
                run.status = "cancelled"
                await db.commit()
                await broadcast_metric(run_id, {"type": "status", "status": "cancelled"})
                return

            # Check for cancellation after final epoch
            if cancel_event.is_set():
                run.status = "cancelled"
                await db.commit()
                await broadcast_metric(run_id, {"type": "status", "status": "cancelled"})
                return

            # Mark as completed
            run.status = "completed"
            run.checkpoint_path = result.get("checkpoint_path") or f"storage/checkpoints/{run_id}/weights/best.pt"
            run.device = result.get("device") or device
            if metrics_history:
                best = max(metrics_history, key=lambda m: m.get("map50", 0))
                run.best_metric = dict(best)
                flag_modified(run, "best_metric")
            await db.commit()
            await broadcast_metric(run_id, {"type": "status", "status": "completed", "checkpoint_path": run.checkpoint_path})

        except Exception as e:
            run.status = "failed"
            run.error_message = str(e)
            await db.commit()
            await broadcast_metric(run_id, {"type": "status", "status": "failed", "error": str(e)})

        finally:
            if tmp_dir and os.path.isdir(tmp_dir):
                try:
                    import shutil
                    shutil.rmtree(tmp_dir, ignore_errors=True)
                except Exception:
                    pass
            if run_id in CANCEL_EVENTS:
                del CANCEL_EVENTS[run_id]
