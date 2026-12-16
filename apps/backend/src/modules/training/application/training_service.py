import asyncio
import logging
import shutil
from contextlib import asynccontextmanager
from math import isfinite
from pathlib import Path
import re
from tempfile import mkdtemp
import yaml
from typing import Dict, Any

from apps.backend.src.database.session import async_session_maker
from apps.backend.src.shared.errors import diagnostic_frames
from apps.backend.src.shared.models import DatasetVersion, TrainingRecipeSnapshot
from apps.backend.src.modules.training.infrastructure.ml_execution import MLUnavailable
from apps.backend.src.modules.training.application.training_jobs import (
    claim_training_run, finish_training_attempt, next_training_run, record_training_metric, renew_training_claim,
)

logger = logging.getLogger(__name__)
QUEUE_POLL_SECONDS = 0.3
HEARTBEAT_SECONDS = 2
SHUTDOWN_GRACE_SECONDS = 2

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
    # Segmentation-specific keys
    "task": (str,),
    "overlap_mask": (bool,),
    "mask_ratio": (int,),
}

PRESET_CONFIGS = {
    "nano-fast": {"epochs": 5, "batch": 8, "imgsz": 416, "workers": 2, "patience": 10},
    "small-accurate": {"epochs": 20, "batch": 8, "imgsz": 640, "workers": 4, "patience": 20},
    "cpu-debug": {"epochs": 1, "batch": 4, "imgsz": 320, "workers": 0, "patience": 5},
    # Segmentation presets
    "segmentation-nano": {"epochs": 10, "batch": 4, "imgsz": 640, "workers": 2, "task": "segment", "patience": 10},
    "segmentation-small": {"epochs": 30, "batch": 8, "imgsz": 640, "workers": 4, "task": "segment", "patience": 20},
}

VALUE_RANGES = {
    "epochs": (1, 10000), "batch": (-1, 1024), "imgsz": (32, 4096), "workers": (0, 64),
    "patience": (0, 10000), "seed": (0, 2**32 - 1), "lr0": (0, 1), "lrf": (0, 1),
    "momentum": (0, 1), "weight_decay": (0, 1), "conf": (0, 1), "iou": (0, 1),
}
MODEL_FILENAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,94}\.(?:pt|ya?ml)\Z")
DEVICE = re.compile(r"auto|cpu|mps|(?:cuda:)?\d{1,3}(?:,\d{1,3})*")

CANCEL_EVENTS: dict[str, asyncio.Event] = {}


class UniqueTrainingKeys(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        mapping = super().construct_mapping(node, deep)
        if len(mapping) != len(node.value):
            raise ValueError("Training YAML contains a duplicate key.")
        return mapping


def validate_training_yaml(yaml_str: str) -> Dict[str, Any]:
    """
    Parses and validates training YAML configuration.
    Raises ValueError for syntax errors, unknown keys, or invalid types.
    """
    try:
        parsed = yaml.load(yaml_str, Loader=UniqueTrainingKeys)
    except (yaml.YAMLError, RecursionError) as error:
        mark = getattr(error, "problem_mark", None)
        location = f" at line {mark.line + 1}" if mark is not None else ""
        raise ValueError(f"Invalid training YAML{location}.") from error

    if not isinstance(parsed, dict):
        raise ValueError("YAML root must be a key-value object")

    for key, val in parsed.items():
        if key not in ALLOWED_YAML_KEYS:
            raise ValueError("Unknown training configuration key. Check the supported keys in a training preset.")

        expected_types = ALLOWED_YAML_KEYS[key]
        if type(val) not in expected_types:
            type_names = " or ".join([t.__name__ for t in expected_types])
            raise ValueError(f"Invalid type for '{key}': expected {type_names}, got {type(val).__name__}")

    for key, (minimum, maximum) in VALUE_RANGES.items():
        if key in parsed and (not minimum <= parsed[key] <= maximum or not isfinite(parsed[key])):
            raise ValueError(f"{key} must be between {minimum} and {maximum}.")
    if parsed.get("batch") == 0:
        raise ValueError("batch must be positive or -1 for automatic sizing.")
    if "model_variant" in parsed and not MODEL_FILENAME.fullmatch(parsed["model_variant"]):
        raise ValueError("model_variant must be a model filename without a directory or URL.")
    if "device" in parsed and not DEVICE.fullmatch(str(parsed["device"])):
        raise ValueError("device must be auto, cpu, mps, or CUDA device indices.")
    if "optimizer" in parsed and not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,31}", parsed["optimizer"]):
        raise ValueError("optimizer must be an optimizer name.")
    return parsed


def interrupt_local_training(run_id: str):
    cancel_event = CANCEL_EVENTS.get(run_id)
    if cancel_event is not None:
        cancel_event.set()


async def _maintain_claim(run_id: str, token: str, ownership_lost: asyncio.Event):
    while True:
        await asyncio.sleep(HEARTBEAT_SECONDS)
        try:
            async with async_session_maker() as db:
                if await renew_training_claim(db, run_id, token):
                    continue
        except Exception:
            # A transient database error can recover on the next heartbeat.
            logger.warning("Could not renew training claim for %s", run_id, exc_info=True)
            continue
        ownership_lost.set()
        return


async def run_training_job_background(run_id: str, shutdown: asyncio.Event | None = None):
    """Run one claimed attempt using only the frozen inputs of the saved job."""
    closing = shutdown if shutdown is not None else asyncio.Event()
    async with async_session_maker() as db:
        run = await claim_training_run(db, run_id)
        if run is None:
            return

        token, attempt = run.worker_token, run.attempt
        ownership_lost = asyncio.Event()
        CANCEL_EVENTS[run_id] = ownership_lost
        heartbeat = asyncio.create_task(_maintain_claim(run_id, token, ownership_lost))
        tmp_dir = None
        metrics_history: list[dict] = []

        def should_stop() -> bool:
            return closing.is_set() or ownership_lost.is_set()

        async def record_epoch(point: dict):
            if should_stop():
                return
            metrics_history.append(point)
            if not await record_training_metric(db, run_id, token, attempt, metrics_history):
                ownership_lost.set()

        try:
            from apps.backend.src.modules.training.infrastructure.yolo_runner import detect_device, is_ultralytics_available, run_epochs

            config = validate_training_yaml(run.config_yaml)
            demo = run.execution_mode == "demo"
            device = "simulation" if demo else await asyncio.to_thread(detect_device, config.get("device", "auto"))
            data_yaml_path = None
            if not demo:
                if not await asyncio.to_thread(is_ultralytics_available):
                    raise MLUnavailable("Install Ultralytics and PyTorch in the backend environment, or start a demo run.")
                from apps.backend.src.modules.datasets.application.dataset_version_service import SNAPSHOT_BLOBS
                from apps.backend.src.modules.datasets.application.dataset_snapshot_service import materialize_training_snapshot

                snapshot = await db.get(DatasetVersion, run.dataset_version_id) if run.dataset_version_id else None
                if not snapshot or snapshot.project_id != run.project_id:
                    raise MLUnavailable("The training run has no frozen dataset. Submit a new run to capture the project.")
                recipe = await db.get(TrainingRecipeSnapshot, run_id)
                if run.augmentation_recipe_id and recipe is None:
                    raise MLUnavailable("The training run has no frozen augmentation recipe. Submit a new run.")
                tmp_dir = mkdtemp(prefix=f"vs-train-{run_id}-")
                data_file = await asyncio.to_thread(
                    materialize_training_snapshot, snapshot.manifest, snapshot.sha256, SNAPSHOT_BLOBS, Path(tmp_dir),
                    recipe.recipe if recipe else None, task_type=config.get("task", "detect"),
                )
                data_yaml_path = str(data_file)

            if should_stop():
                raise asyncio.CancelledError()
            result = await run_epochs(
                epochs=int(config.get("epochs", 5)), run_id=run_id, config=config,
                is_cancelled=should_stop, on_epoch=record_epoch, data_yaml_path=data_yaml_path,
                model_variant=run.model_variant or "yolov8n.pt", device=device, demo_mode=demo,
                artifact_directory=token, task_type=config.get("task", "detect"),
            )
            if should_stop():
                raise asyncio.CancelledError()
            await finish_training_attempt(
                db, run_id, token, attempt, "completed", checkpoint_path=result["checkpoint_path"],
                device=result.get("device") or device,
                best_metric=max(metrics_history, key=lambda point: point.get("map50", 0), default=None),
            )
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                # An executor may still be writing. Let the claim expire before allowing another attempt.
                raise
            await db.rollback()
            if closing.is_set() and not ownership_lost.is_set():
                await finish_training_attempt(db, run_id, token, attempt, "queued")
        except MLUnavailable as error:
            await db.rollback()
            await finish_training_attempt(db, run_id, token, attempt, "failed", error_message=str(error))
        except Exception as error:
            await db.rollback()
            logger.error(
                "Training job failed run_id=%s attempt=%s exception=%s\n%s",
                run_id, attempt, type(error).__name__, diagnostic_frames(error),
            )
            await finish_training_attempt(
                db, run_id, token, attempt, "failed",
                error_message="Training stopped unexpectedly. Check the local backend log for this run ID.",
            )
        finally:
            heartbeat.cancel()
            await asyncio.gather(heartbeat, return_exceptions=True)
            if CANCEL_EVENTS.get(run_id) is ownership_lost:
                CANCEL_EVENTS.pop(run_id)
            if tmp_dir is not None and not asyncio.current_task().cancelling():
                shutil.rmtree(tmp_dir, ignore_errors=True)


async def _run_training_queue(shutdown: asyncio.Event):
    while not shutdown.is_set():
        try:
            async with async_session_maker() as db:
                run_id = await next_training_run(db)
            if run_id and not shutdown.is_set():
                await run_training_job_background(run_id, shutdown)
                continue
        except Exception:
            logger.exception("Training queue could not process the next job")
        try:
            await asyncio.wait_for(shutdown.wait(), timeout=QUEUE_POLL_SECONDS)
        except TimeoutError:
            continue


@asynccontextmanager
async def training_queue():
    """Recover expired claims and drain queued work while the API is serving."""
    shutdown = asyncio.Event()
    worker = asyncio.create_task(_run_training_queue(shutdown))
    try:
        yield
    finally:
        shutdown.set()
        try:
            await asyncio.wait_for(worker, timeout=SHUTDOWN_GRACE_SECONDS)
        except TimeoutError:
            logger.info("Training will be recovered when the current claim expires")
