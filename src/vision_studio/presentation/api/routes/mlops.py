from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, jsonify, request
from pymongo.database import Database

from vision_studio.application.services.di_container import Container
from vision_studio.presentation.api.auth import require_auth

mlops_bp = Blueprint("mlops", __name__)
DEFAULT_SETTINGS = {
    "activeLearningEnabled": True,
    "confidenceThreshold": 0.25,
    "nmsIouThreshold": 0.45,
    "uncertaintyThreshold": 0.60,
}


@mlops_bp.route("/train", methods=["POST"])
@require_auth
def start_training():
    return jsonify({"error": "Train models in the Electron Training workspace. This web runtime records inference experiments."}), 501


@mlops_bp.route("/jobs/<job_id>", methods=["GET"])
@mlops_bp.route("/deploy/<job_id>", methods=["POST"])
@require_auth
def unavailable_job(job_id):
    return jsonify({"error": "No recorded web training job with that ID."}), 404


@mlops_bp.route("/models", methods=["GET"])
@require_auth
@inject
def get_models(db: Database[dict[str, Any]] = Provide[Container.db]):
    project = db.projects.find_one({"id": request.args.get("project_id")})
    if not project:
        return jsonify({"error": "Project not found."}), 404
    config = project.get("domain_config", {})
    path = config.get("model_weights_path")
    return jsonify([{
        "id": path, "name": path.rsplit("/", 1)[-1], "architecture": config.get("model_type", "yolo"),
        "status": "Configured",
    }] if isinstance(path, str) and path else [])


@mlops_bp.route("/settings", methods=["GET", "PUT"])
@require_auth
@inject
def settings(db: Database[dict[str, Any]] = Provide[Container.db]):
    project_id = request.args.get("project_id")
    project = db.projects.find_one({"id": project_id}, {"mlops_settings": 1})
    if not project:
        return jsonify({"error": "Project not found."}), 404
    if request.method == "PUT":
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or not body or set(body) - DEFAULT_SETTINGS.keys():
            return jsonify({"error": "Provide valid MLOps settings."}), 400
        for key, value in body.items():
            valid = type(value) is bool if key == "activeLearningEnabled" else (
                type(value) in (float, int) and 0 <= value <= 1
            )
            if not valid:
                return jsonify({"error": f"Invalid value for {key}."}), 400
        project = db.projects.find_one_and_update(
            {"id": project_id},
            {"$set": {f"mlops_settings.{key}": value for key, value in body.items()}},
            return_document=True,
        )
        if not project:
            return jsonify({"error": "Project not found."}), 404
    return jsonify({**DEFAULT_SETTINGS, **project.get("mlops_settings", {})})
