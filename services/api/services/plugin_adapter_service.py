from abc import ABC, abstractmethod
from typing import Dict, Any, List


class CVStudioModelAdapter(ABC):
    """
    Standard interface for custom computer vision model adapters
    (YOLO, RT-DETR, Co-DETR, GroundingDINO, Faster R-CNN, etc.).
    """

    @abstractmethod
    def train(self, config: Dict[str, Any], dataset_path: str, output_dir: str) -> Dict[str, Any]:
        """Runs model training and returns final metrics dictionary."""
        pass

    @abstractmethod
    def val(self, checkpoint: str, dataset_path: str) -> Dict[str, Any]:
        """Evaluates model checkpoint and returns validation metrics (e.g. mAP50)."""
        pass

    @abstractmethod
    def infer(self, checkpoint: str, image_path: str, conf: float = 0.25) -> List[Dict[str, Any]]:
        """Runs image inference and returns list of detection objects."""
        pass

    @abstractmethod
    def export(self, checkpoint: str, format: str, **kwargs) -> str:
        """Exports checkpoint to target format (onnx, openvino, engine, etc.)."""
        pass


class PluginManager:
    """Manages discovery and lifecycle of custom model plugins."""

    def __init__(self):
        self._plugins: Dict[str, CVStudioModelAdapter] = {}

    def register_plugin(self, name: str, adapter_instance: Any):
        if not isinstance(adapter_instance, CVStudioModelAdapter):
            raise TypeError(f"Plugin {name} must inherit from CVStudioModelAdapter and implement all abstract methods.")
        self._plugins[name] = adapter_instance

    def get_plugin(self, name: str) -> CVStudioModelAdapter:
        if name not in self._plugins:
            raise KeyError(f"Plugin '{name}' not found. Available: {list(self._plugins.keys())}")
        return self._plugins[name]

    def list_plugins(self) -> List[Dict[str, Any]]:
        return [
            {"plugin_name": k, "class": v.__class__.__name__, "status": "active"}
            for k, v in self._plugins.items()
        ]


# Singleton instance
plugin_manager = PluginManager()

