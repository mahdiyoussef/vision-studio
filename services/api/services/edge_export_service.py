import importlib.util
from typing import Dict, Any, List


EDGE_PRESETS: Dict[str, Dict[str, Any]] = {
    "jetson_orin": {
        "target_name": "NVIDIA Jetson Orin / Xavier",
        "format": "engine",
        "device": "cuda:0",
        "half": True,
        "workspace": 4,
        "batch": 1,
        "runtime": "TensorRT 8.6+",
        "package": "tensorrt",
    },
    "coral_edge_tpu": {
        "target_name": "Google Coral Edge TPU",
        "format": "tflite",
        "int8": True,
        "device": "tpu",
        "batch": 1,
        "runtime": "libedgetpu",
        "package": "pycoral",
    },
    "ncs2_openvino": {
        "target_name": "Intel OpenVINO / NCS2",
        "format": "openvino",
        "half": True,
        "device": "CPU/MYRIAD",
        "batch": 1,
        "runtime": "OpenVINO 2024+",
        "package": "openvino",
    },
    "browser_onnx": {
        "target_name": "Browser WebAssembly / WebGPU (ONNX)",
        "format": "onnx",
        "simplify": True,
        "opset": 12,
        "device": "wasm/webgpu",
        "batch": 1,
        "runtime": "ONNX Runtime Web",
        "package": "onnxruntime-web",
    },
}


class EdgeExportService:
    """
    Generates one-click deployment bundles, conversion configurations,
    and tailored deployment scripts for edge accelerators.
    """

    @staticmethod
    def list_presets() -> List[Dict[str, Any]]:
        return [{"preset_id": k, **v} for k, v in EDGE_PRESETS.items()]

    @staticmethod
    def get_preset(preset_id: str) -> Dict[str, Any]:
        preset = EDGE_PRESETS.get(preset_id)
        if not preset:
            raise ValueError(f"Unknown edge preset: {preset_id}. Available: {list(EDGE_PRESETS.keys())}")
        return preset

    @staticmethod
    def generate_deploy_readme(preset_id: str, model_name: str = "custom_model") -> str:
        preset = EdgeExportService.get_preset(preset_id)
        target = preset["target_name"]
        fmt = preset["format"]

        return f"""# Deployment Guide: {target}
Model: {model_name}
Target Format: {fmt}
Runtime Engine: {preset.get('runtime')}

## Prerequisites
- Accelerator: {target}
- Recommended package: `{preset.get('package')}`
- Device target: `{preset.get('device')}`

## Quickstart
1. Place `{model_name}.{fmt}` in your project directory.
2. Run inference:
```bash
python3 infer_sample.py --model {model_name}.{fmt} --image sample.jpg
```

## Optimization Flags
- Precision: {'FP16' if preset.get('half') else 'INT8' if preset.get('int8') else 'FP32'}
- Batch size: {preset.get('batch')}
"""

    @staticmethod
    def generate_inference_script(preset_id: str) -> str:
        preset = EdgeExportService.get_preset(preset_id)
        fmt = preset["format"]
        package = preset["package"]
        if fmt == "onnx":
            body = """import argparse
import importlib.util
import time
from pathlib import Path

if importlib.util.find_spec("onnxruntime") is None:
    raise RuntimeError("ONNX Runtime is unavailable. Install onnxruntime before running this bundle.")

import cv2
import numpy as np
import onnxruntime as ort

def run_inference(model_path: str, image_path: str):
    model = Path(model_path)
    image = Path(image_path)
    if not model.is_file():
        raise FileNotFoundError(f"Model artifact not found: {model}")
    if not image.is_file():
        raise FileNotFoundError(f"Image not found: {image}")
    pixels = cv2.imread(str(image))
    if pixels is None:
        raise ValueError(f"Could not decode image: {image}")
    session = ort.InferenceSession(str(model), providers=["CPUExecutionProvider"])
    input_name = session.get_inputs()[0].name
    shape = session.get_inputs()[0].shape
    height = int(shape[2]) if len(shape) > 2 and isinstance(shape[2], int) else 640
    width = int(shape[3]) if len(shape) > 3 and isinstance(shape[3], int) else 640
    resized = cv2.resize(pixels, (width, height)).astype(np.float32) / 255.0
    tensor = np.transpose(resized, (2, 0, 1))[None, ...]
    start = time.perf_counter()
    outputs = session.run(None, {input_name: tensor})
    latency = (time.perf_counter() - start) * 1000.0
    print(f"ONNX inference complete: {latency:.2f} ms; outputs={len(outputs)}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="model.onnx")
    parser.add_argument("--image", required=True)
    args = parser.parse_args()
    run_inference(args.model, args.image)
"""
        else:
            body = f"""import argparse
import importlib.util
import time

required = "{package}"
if importlib.util.find_spec(required) is None:
    raise RuntimeError(
        "The {preset['target_name']} runtime package '{{required}}' is unavailable. "
        "This bundle is a deployment configuration, not a simulated execution."
    )

def run_inference(model_path: str, image_path: str):
    from pathlib import Path
    if not Path(model_path).is_file():
        raise FileNotFoundError(f"Model artifact not found: {{model_path}}")
    if not Path(image_path).is_file():
        raise FileNotFoundError(f"Image not found: {{image_path}}")
    raise RuntimeError(
        "The target runner is installed but target-specific conversion and launch "
        "must be completed on {preset['target_name']}; no simulated prediction is produced."
    )

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="model.{fmt}")
    parser.add_argument("--image", required=True)
    args = parser.parse_args()
    run_inference(args.model, args.image)
"""
        return f"# Auto-generated edge inference script for {preset['target_name']}\n" + body

    @staticmethod
    def package_edge_bundle(preset_id: str, model_id: str, model_name: str = "detector") -> Dict[str, Any]:
        preset = EdgeExportService.get_preset(preset_id)
        readme = EdgeExportService.generate_deploy_readme(preset_id, model_name)
        script = EdgeExportService.generate_inference_script(preset_id)
        package = preset["package"]
        runtime_available = (
            importlib.util.find_spec("onnxruntime") is not None
            if preset["format"] == "onnx"
            else importlib.util.find_spec(package) is not None
        )
        bundle_status = "ready" if runtime_available else "runtime-unavailable"

        return {
            "model_id": model_id,
            "preset_id": preset_id,
            "target_name": preset["target_name"],
            "format": preset["format"],
            "readme_md": readme,
            "infer_script_py": script,
            "config": preset,
            "bundle_status": bundle_status,
        }
