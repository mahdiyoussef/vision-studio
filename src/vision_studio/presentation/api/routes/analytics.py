from dependency_injector.wiring import Provide, inject
from flask import Blueprint, jsonify, request

from vision_studio.application.services.di_container import Container
from vision_studio.infrastructure.persistence.mongo_statistics import MongoStatistics
from vision_studio.presentation.api.auth import require_auth

analytics_bp = Blueprint("analytics", __name__)


@analytics_bp.route("/", methods=["GET"])
@require_auth
@inject
def get_analytics(statistics: MongoStatistics = Provide[Container.statistics]):
    project_id = request.args.get("project_id", "").strip()
    days = request.args.get("days", "7")
    experiment_id = request.args.get("experiment_id")
    if not project_id or len(project_id) > 128 or days not in {"7", "30", "90"}:
        return jsonify({"error": "Provide a project ID and a range of 7, 30, or 90 days."}), 400
    if not statistics.has_project(project_id):
        return jsonify({"error": "Project not found."}), 404
    if experiment_id is not None and not statistics.get_experiment(project_id, experiment_id):
        return jsonify({"error": "Experiment not found in this project."}), 404
    return jsonify(statistics.summarize(project_id, int(days), experiment_id))


@analytics_bp.route("/experiments", methods=["GET", "POST"])
@require_auth
@inject
def experiments(statistics: MongoStatistics = Provide[Container.statistics]):
    project_id = request.args.get("project_id", "").strip()
    if not project_id or len(project_id) > 128:
        return jsonify({"error": "Provide a project ID."}), 400
    if not statistics.has_project(project_id):
        return jsonify({"error": "Project not found."}), 404
    if request.method == "GET":
        return jsonify(statistics.list_experiments(project_id))

    body = request.get_json(silent=True)
    name = body.get("name") if isinstance(body, dict) else None
    if not isinstance(name, str) or not 0 < len(name.strip()) <= 120:
        return jsonify({"error": "Enter an experiment name of 1 to 120 characters."}), 400
    return jsonify(statistics.create_experiment(project_id, name.strip())), 201
