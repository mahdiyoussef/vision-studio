import uuid
from collections.abc import Callable
from math import isfinite
from pathlib import Path
from typing import Any, List

import numpy as np

from vision_studio.domain.entities.detection import Detection
from vision_studio.domain.ports.model_port import IModelAdapter, ModelInfo
from vision_studio.domain.value_objects.bounding_box import BoundingBox
from vision_studio.domain.value_objects.class_label import ClassLabel

YOLO: Callable[[str], Any] | None
try:
    from ultralytics import YOLO as YOLOModel
except ImportError:
    YOLO = None
else:
    YOLO = YOLOModel

class YOLOAdapter(IModelAdapter):
    """Infrastructure adapter for Ultralytics YOLO models."""

    def __init__(self):
        self._model = None
        self._weights_path = None
        self._device = None

    def load(self, weights_path: Path, device: str = "cuda") -> None:
        if YOLO is None:
            raise RuntimeError("ultralytics is not installed. Please run: pip install ultralytics")
        self._weights_path = weights_path
        self._device = device
        self._model = YOLO(str(weights_path))
        self._model.to(device)

    def predict(self, frame: np.ndarray, conf_threshold: float = 0.25) -> List[Detection]:
        if self._model is None:
            raise RuntimeError("Model is not loaded. Call load() first.")

        results = self._model.predict(frame, conf=conf_threshold, verbose=False)
        if len(results) != 1 or results[0].boxes is None:
            raise RuntimeError("The configured model did not return object detections.")
        result = results[0]
        detections = []
        for box in result.boxes:
            x1, y1, x2, y2 = map(float, box.xyxy[0].tolist())
            confidence = float(box.conf.item())
            class_id = int(box.cls.item())
            if not all(map(isfinite, (x1, y1, x2, y2, confidence))) or not 0 <= confidence <= 1 or x1 >= x2 or y1 >= y2:
                raise RuntimeError("The model returned an invalid detection.")
            detections.append(Detection(
                id=str(uuid.uuid4()), session_id="", class_label=ClassLabel(class_id, result.names[class_id]),
                confidence=confidence, bounding_box=BoundingBox(x1, y1, x2 - x1, y2 - y1),
            ))
        return detections

    def get_info(self) -> ModelInfo:
        return ModelInfo(
            name=self._weights_path.stem if self._weights_path else "YOLO_Unknown",
            architecture="YOLO",
            input_size=(640, 640),
            num_classes=len(self._model.names) if self._model else 0
        )

    def unload(self) -> None:
        self._model = None
