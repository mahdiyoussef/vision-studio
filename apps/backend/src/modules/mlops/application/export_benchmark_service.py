"""Publish verified ONNX exports from a real training checkpoint."""
import os
from pathlib import Path
import shutil
import tempfile

from apps.backend.src.modules.training.infrastructure.ml_execution import MLUnavailable, require_checkpoint

EXPORTS_DIR = Path("storage/exports").resolve()
SUPPORTED_FORMATS = {"onnx", "openvino", "torchscript", "tflite", "coreml"}


def export_model(checkpoint_path: str, model_id: str, fmt: str) -> dict:
    fmt = fmt.lower()
    if fmt not in SUPPORTED_FORMATS:
        raise ValueError(f"Unsupported format '{fmt}'.")
    if fmt != "onnx":
        raise MLUnavailable(f"{fmt} export validation is unavailable. Use ONNX.")
    checkpoint = require_checkpoint(checkpoint_path)
    try:
        import onnx
        from ultralytics import YOLO
    except ImportError as error:
        raise MLUnavailable("Install Ultralytics and ONNX in the backend environment to export a model.") from error

    destination = EXPORTS_DIR / model_id
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".export-", dir=destination) as staging:
        stage = Path(staging)
        weights = stage / "weights.pt"
        shutil.copyfile(checkpoint, weights)
        try:
            produced = Path(YOLO(str(weights)).export(format=fmt, imgsz=640, verbose=False))
            if produced.resolve().parent != stage or produced.suffix != ".onnx":
                raise ValueError("Unexpected export location or type")
            if not produced.is_file() or produced.stat().st_size == 0:
                raise ValueError("Empty export")
            # Validate the serialized model and keep the published artifact self-contained.
            artifact = onnx.load(str(produced), load_external_data=False)
            if any(tensor.data_location == onnx.TensorProto.EXTERNAL for tensor in artifact.graph.initializer):
                raise ValueError("External ONNX tensor data is unsupported")
            onnx.checker.check_model(artifact)
        except Exception as error:
            raise MLUnavailable("ONNX export failed validation. Check the model and export runtime.") from error
        size_mb = produced.stat().st_size / (1024 * 1024)
        published = destination / "model.onnx"
        os.replace(produced, published)
    return {"format": fmt, "path": str(published), "size_mb": size_mb, "status": "ready"}
