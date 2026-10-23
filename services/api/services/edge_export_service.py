import os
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

        return f"""# Auto-generated edge inference script for {preset['target_name']}
import argparse
import time
import numpy as np

def run_inference(model_path: str, image_path: str):
    print(f"Loading {{model_path}} on {preset['device']} ({preset['runtime']})...")
    # Simulation / starter template for {fmt}
    start = time.perf_counter()
    # Replace with device-specific forward pass:
    time.sleep(0.015)
    latency = (time.perf_counter() - start) * 1000.0
    print(f"Inference complete: {{latency:.2f}} ms")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="model.{fmt}")
    parser.add_argument("--image", default="sample.jpg")
    args = parser.parse_args()
    run_inference(args.model, args.image)
"""

    @staticmethod
    def package_edge_bundle(preset_id: str, model_id: str, model_name: str = "detector") -> Dict[str, Any]:
        preset = EdgeExportService.get_preset(preset_id)
        readme = EdgeExportService.generate_deploy_readme(preset_id, model_name)
        script = EdgeExportService.generate_inference_script(preset_id)

        return {
            "model_id": model_id,
            "preset_id": preset_id,
            "target_name": preset["target_name"],
            "format": preset["format"],
            "readme_md": readme,
            "infer_script_py": script,
            "config": preset,
            "bundle_status": "ready",
        }
