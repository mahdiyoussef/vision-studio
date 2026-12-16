"""Reproducibility Snapshot Service.

Ensures CV training runs can be deterministically audited and reproduced:
- Captures environment state (Python, PyTorch, Albumentations, YOLO versions)
- Captures dataset version hash, augmentation recipe spec, and training config
- Enables one-click exact experiment replay
"""
import sys
import subprocess
from datetime import datetime, timezone
from typing import Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from apps.backend.src.shared.models import TrainingRun, ReproducibilityRecord, DatasetVersion, TrainingRecipeSnapshot


def get_current_git_commit() -> Optional[str]:
    """Retrieves current git commit hash if available."""
    try:
        out = subprocess.check_output(["git", "rev-parse", "HEAD"], stderr=subprocess.DEVNULL)
        return out.decode("utf-8").strip()
    except Exception:
        return None


def capture_environment_packages() -> Dict[str, str]:
    """Captures key Computer Vision and ML package versions."""
    packages = [
        "torch", "torchvision", "ultralytics", "albumentations",
        "opencv-python-headless", "numpy", "scipy", "scikit-image",
        "pydantic", "fastapi"
    ]
    env_versions = {}
    for pkg in packages:
        try:
            mod = __import__(pkg.replace("-", "_"))
            env_versions[pkg] = getattr(mod, "__version__", "installed")
        except Exception:
            pass
    return env_versions


async def create_training_snapshot(training_run_id: str, db: AsyncSession) -> Dict[str, Any]:
    """Snapshots the exact state for a training run."""
    run_q = select(TrainingRun).where(TrainingRun.id == training_run_id)
    run_res = await db.execute(run_q)
    run = run_res.scalar_one_or_none()
    if not run:
        raise ValueError(f"Training run not found: {training_run_id}")

    dataset_sha = None
    if run.dataset_version_id:
        ds_q = select(DatasetVersion).where(DatasetVersion.id == run.dataset_version_id)
        ds_res = await db.execute(ds_q)
        ds = ds_res.scalar_one_or_none()
        if ds:
            dataset_sha = ds.sha256

    recipe = await db.get(TrainingRecipeSnapshot, training_run_id)
    snapshot_data = {
        "training_run_id": training_run_id,
        "model_variant": run.model_variant,
        "config_yaml": run.config_yaml,
        "dataset_version_id": run.dataset_version_id,
        "dataset_sha256": dataset_sha,
        "augmentation_recipe_id": run.augmentation_recipe_id,
        "augmentation_recipe": recipe.recipe if recipe else None,
        "git_commit": get_current_git_commit(),
        "python_version": sys.version.split()[0],
        "installed_packages": capture_environment_packages(),
        "captured_at": datetime.now(timezone.utc).isoformat(),
    }

    record = ReproducibilityRecord(
        training_run_id=training_run_id,
        snapshot_data=snapshot_data,
    )
    db.add(record)
    await db.commit()

    return {
        "training_run_id": training_run_id,
        "snapshot_data": snapshot_data,
        "created_at": record.created_at,
    }


async def get_training_snapshot(training_run_id: str, db: AsyncSession) -> Dict[str, Any]:
    """Retrieve existing snapshot or generate on demand."""
    q = select(ReproducibilityRecord).where(ReproducibilityRecord.training_run_id == training_run_id)
    res = await db.execute(q)
    rec = res.scalar_one_or_none()
    if rec:
        return {
            "training_run_id": training_run_id,
            "snapshot_data": rec.snapshot_data,
            "created_at": rec.created_at,
        }
    return await create_training_snapshot(training_run_id, db)


def environment_drift(snapshot: Dict[str, Any]) -> Dict[str, Any]:
    current_packages = capture_environment_packages()
    captured_packages = snapshot.get("installed_packages") or {}
    package_drift = {}
    for name in sorted(set(captured_packages) | set(current_packages)):
        before = captured_packages.get(name)
        after = current_packages.get(name)
        if before != after:
            package_drift[name] = {"captured": before, "current": after, "changed": after is not None}
    current_commit = get_current_git_commit()
    return {
        "python": {
            "captured": snapshot.get("python_version"),
            "current": sys.version.split()[0],
            "changed": snapshot.get("python_version") != sys.version.split()[0],
        },
        "git_commit": {
            "captured": snapshot.get("git_commit"),
            "current": current_commit,
            "changed": snapshot.get("git_commit") not in (None, current_commit),
        },
        "packages": package_drift,
        "exact_replay_supported": not package_drift and (
            snapshot.get("python_version") == sys.version.split()[0]
        ) and snapshot.get("git_commit") in (None, current_commit),
    }

