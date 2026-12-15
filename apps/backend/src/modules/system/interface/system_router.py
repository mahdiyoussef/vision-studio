"""Runtime information for the desktop Settings panel."""

import asyncio
import importlib
import platform
import shutil
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from fastapi import APIRouter

router = APIRouter(prefix="/system", tags=["System"])


def _runtime_diagnostics():
    packages = {}
    for name in ("torch", "ultralytics", "onnxruntime", "albumentations"):
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = None

    cuda_devices = []
    accelerator_error = None
    if packages["torch"]:
        try:
            torch = importlib.import_module("torch")
            if torch.cuda.is_available():
                for index in range(torch.cuda.device_count()):
                    cuda_devices.append({"index": index, "name": torch.cuda.get_device_name(index)})
        except (ImportError, OSError, RuntimeError) as exc:
            accelerator_error = type(exc).__name__
    data_directory = Path.cwd()
    space = shutil.disk_usage(data_directory)
    return {
        "python_version": platform.python_version(),
        "os": platform.system(),
        "architecture": platform.machine(),
        "packages": packages,
        "cuda_devices": cuda_devices,
        "accelerator_error": accelerator_error,
        "data_directory": str(data_directory),
        "free_bytes": space.free,
    }


@router.get("/diagnostics")
async def runtime_diagnostics():
    return await asyncio.to_thread(_runtime_diagnostics)
