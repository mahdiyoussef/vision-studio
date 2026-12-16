from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from vision_studio.application.dtos.inference_dto import (
    LOW_CONFIDENCE_THRESHOLD,
    DetectionDTO,
    InferenceResultDTO,
)
from vision_studio.domain.entities.inspection_session import InspectionSession
from vision_studio.domain.ports.model_port import IModelAdapter
from vision_studio.domain.ports.repositories import (
    IDetectionRepository,
    IMeasurementRepository,
    IProjectRepository,
    ISessionRepository,
)
from vision_studio.infrastructure.ml.active_learning_service import (
    ActiveLearningService,
)


class RunInferenceUseCase:
    """Run the configured model and record one real observation on success."""

    def __init__(
        self,
        project_repo: IProjectRepository,
        session_repo: ISessionRepository,
        detection_repo: IDetectionRepository,
        measurement_repo: IMeasurementRepository,
        model_registry: dict[str, Callable[[], IModelAdapter]],
        active_learning: ActiveLearningService | None = None,
        record_observation: Callable[[str, InferenceResultDTO, str | None, bool], None] | None = None,
        model_directory: str | Path = "data/models",
    ):
        self.project_repo = project_repo
        self.session_repo = session_repo
        self.detection_repo = detection_repo
        self.measurement_repo = measurement_repo
        self.model_registry = model_registry
        self.active_learning = active_learning
        self.record_observation = record_observation
        self.model_directory = Path(model_directory).resolve()
        self._loaded_model: tuple[tuple[str, Path], IModelAdapter] | None = None

    def execute(
        self, project_id: str, session_id: str, frame: np.ndarray, experiment_id: str | None = None,
    ) -> InferenceResultDTO:
        project = self.project_repo.get_by_id(project_id)
        if not project:
            raise ValueError(f"Project {project_id} not found.")
        model_type = project.domain_config.model_type
        adapter_factory = self.model_registry.get(model_type)
        if adapter_factory is None:
            raise ValueError(f"Model type '{model_type}' is unavailable in the web runtime.")

        configured = project.domain_config.model_weights_path
        weights = (self.model_directory / configured).resolve() if isinstance(configured, str) and configured else None
        if weights is None or not weights.is_relative_to(self.model_directory) or weights.suffix.lower() != ".pt" or not weights.is_file():
            raise ValueError("Configure a local YOLO weights file in the server model directory before running inference.")

        key = (model_type, weights)
        if not self._loaded_model or self._loaded_model[0] != key:
            adapter = adapter_factory()
            adapter.load(weights, device="cpu")
            self._loaded_model = (key, adapter)
        settings = project.inference_settings
        detections = self._loaded_model[1].predict(frame, float(settings.get("confidenceThreshold", 0.25)))
        for detection in detections:
            detection.session_id = session_id
        if self.session_repo.get_by_id(session_id) is None:
            self.session_repo.create(InspectionSession(id=session_id, project_id=project_id))
        self.detection_repo.save_batch(detections)
        self.measurement_repo.save_batch([])
        queued = bool(self.active_learning and settings.get("activeLearningEnabled", True) and self.active_learning.collect_if_uncertain(
            frame, detections, threshold=float(settings.get("uncertaintyThreshold", LOW_CONFIDENCE_THRESHOLD)),
        ))
        result = InferenceResultDTO(
            session_id=session_id,
            detections=[
                DetectionDTO(
                    id=detection.id,
                    class_name=detection.class_label.name,
                    confidence=detection.confidence,
                    bbox_x=detection.bounding_box.x,
                    bbox_y=detection.bounding_box.y,
                    bbox_w=detection.bounding_box.w,
                    bbox_h=detection.bounding_box.h,
                )
                for detection in detections
            ],
            measurements=[],
            timestamp=datetime.now(timezone.utc),
        )
        if self.record_observation is not None:
            self.record_observation(project_id, result, experiment_id, queued)
        return result
