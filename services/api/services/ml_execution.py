"""Shared execution-mode and checkpoint verification for ML entry points."""
import os
from pathlib import Path


class MLUnavailable(RuntimeError):
    """A requested real operation lacks a usable runtime or artifact."""


def training_mode(demo_mode: bool) -> str:
    return "demo" if demo_mode or os.getenv("VISION_STUDIO_FORCE_SIM") == "1" else "real"


def require_checkpoint(path: str | None) -> Path:
    if not path:
        raise MLUnavailable("No model checkpoint is available. Complete a real training run first.")
    checkpoint = Path(path)
    try:
        with checkpoint.open("rb") as stream:
            header = stream.read(64)
    except OSError as error:
        raise MLUnavailable("The model checkpoint could not be opened.") from error
    if not header or header.startswith(b"VISION-STUDIO-"):
        raise MLUnavailable("The checkpoint is empty or simulated. Use a real trained model.")
    return checkpoint


def require_real_run(run) -> Path:
    if run is None or run.status != "completed" or run.execution_mode != "real":
        raise MLUnavailable("Only completed real training runs can supply production artifacts.")
    return require_checkpoint(run.checkpoint_path)
