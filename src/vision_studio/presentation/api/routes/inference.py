from uuid import uuid4

import cv2
import numpy as np
from dependency_injector.wiring import Provide, inject
from flask import Blueprint, current_app, jsonify, request

from vision_studio.application.services.di_container import Container
from vision_studio.application.use_cases.run_inference import RunInferenceUseCase
from vision_studio.infrastructure.persistence.mongo_statistics import MongoStatistics
from vision_studio.presentation.api.auth import require_auth

inference_bp = Blueprint("inference", __name__)
MAX_IMAGE_BYTES = 16 * 1024 * 1024


@inference_bp.route("/predict", methods=["POST"])
@require_auth
@inject
def predict(
    use_case: RunInferenceUseCase = Provide[Container.run_inference_use_case],
    statistics: MongoStatistics = Provide[Container.statistics],
):
    project_id = (request.form.get("project_id") or request.args.get("project_id", "")).strip()
    experiment_id = request.form.get("experiment_id")
    if not project_id or len(project_id) > 128:
        return jsonify({"error": "A project ID is required."}), 400
    if not statistics.has_project(project_id):
        return jsonify({"error": "Project not found."}), 404
    if experiment_id is not None and not statistics.get_experiment(project_id, experiment_id):
        return jsonify({"error": "Experiment not found in this project."}), 404
    file = request.files.get("image")
    if file is None:
        return jsonify({"error": "An image file is required."}), 400
    contents = file.read(MAX_IMAGE_BYTES + 1)
    if not contents or len(contents) > MAX_IMAGE_BYTES:
        return jsonify({"error": "Upload an image no larger than 16 MiB."}), 400
    try:
        frame = cv2.imdecode(np.frombuffer(contents, np.uint8), cv2.IMREAD_COLOR)
    except cv2.error:
        frame = None
    if frame is None:
        return jsonify({"error": "The uploaded file could not be decoded as an image."}), 400
    try:
        result = use_case.execute(project_id, str(uuid4()), frame, experiment_id)
    except RuntimeError:
        current_app.logger.exception("Inference runtime failed")
        return jsonify({"error": "The configured inference runtime is unavailable."}), 503

    return jsonify({
        "project_id": project_id,
        "experiment_id": experiment_id,
        "session_id": result.session_id,
        "timestamp": result.timestamp.isoformat(),
        "detections": [
            {"class_name": detection.class_name, "confidence": detection.confidence, "box": list(detection.xyxy)}
            for detection in result.detections
        ],
        "measurements": [],
    })
