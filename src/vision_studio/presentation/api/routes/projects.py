import uuid
from pathlib import PurePosixPath
from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint, jsonify, request
from pymongo.database import Database

from vision_studio.application.services.di_container import Container
from vision_studio.application.services.plugin_manager import PluginManager
from vision_studio.application.use_cases.manage_project import ManageProjectUseCase
from vision_studio.domain.entities.domain_config import (
    FilterStep,
    MeasurementGeometry,
    MeasurementRule,
)
from vision_studio.domain.entities.project import DomainConfig, Project
from vision_studio.domain.value_objects.tolerance import ToleranceBand
from vision_studio.presentation.api.auth import require_admin, require_auth

projects_bp = Blueprint("projects", __name__)


def weights_path(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Enter a relative .pt filename under the server model directory.")
    value = value.strip()
    path = PurePosixPath(value)
    if value and (len(value) > 240 or path.is_absolute() or ".." in path.parts or
                  path.suffix.lower() != ".pt" or "\\" in value or "\x00" in value):
        raise ValueError("Enter a relative .pt filename under the server model directory.")
    return value


@projects_bp.route("/plugins", methods=["GET"])
@require_admin
@inject
def list_plugins(
    plugin_manager: PluginManager = Provide[Container.plugin_manager]
):
    plugin_manager.discover_and_load()
    configs = plugin_manager.list_configs()

    return jsonify([{
        "domain_name": c.domain_name,
        "model_type": c.model_type,
        "classes": [cls.name for cls in c.class_definitions]
    } for c in configs])

@projects_bp.route("/from_plugin", methods=["POST"])
@require_admin
@inject
def create_project_from_plugin(
    use_case: ManageProjectUseCase = Provide[Container.manage_project_use_case],
    plugin_manager: PluginManager = Provide[Container.plugin_manager]
):
    data = request.json
    domain_name = data.get("domain_name")

    plugin_manager.discover_and_load()
    config = plugin_manager.get_config(domain_name)

    if not config:
        return jsonify({"error": f"Plugin {domain_name} not found"}), 404

    project = Project(
        id=str(uuid.uuid4()),
        name=data.get("name", f"Project - {domain_name}"),
        description=f"Auto-generated from plugin {domain_name}",
        domain_config=config
    )

    use_case.create_project(project)

    return jsonify({
        "id": project.id,
        "name": project.name,
        "status": "created"
    }), 201

@projects_bp.route("", methods=["POST"])
@require_admin
@inject
def create_project(
    use_case: ManageProjectUseCase = Provide[Container.manage_project_use_case]
):
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("name"), str) or not data["name"].strip():
        return jsonify({"error": "Name is required"}), 400

    domain_data = data.get("domain_config", {})
    if not isinstance(domain_data, dict):
        return jsonify({"error": "Provide a valid domain configuration."}), 400
    configured_weights = weights_path(domain_data.get("model_weights_path", ""))

    tolerances = {}
    for k, v in domain_data.get("tolerances", {}).items():
        tolerances[k] = ToleranceBand(
            nominal=v.get("nominal_value", 0.0),
            upper=v.get("upper_bound", 0.0),
            lower=v.get("lower_bound", 0.0)
        )

    domain_config = DomainConfig(
        domain_name=domain_data.get("domain_name", "custom_domain"),
        model_type=domain_data.get("model_type", "yolo"),
        model_weights_path=configured_weights,
        camera_protocol=domain_data.get("camera_protocol", "uvc"),
        camera_connection=domain_data.get("camera_connection", "0"),
        tolerance_thresholds=tolerances
    )

    project = Project(
        id=str(uuid.uuid4()),
        name=data["name"],
        description=data.get("description", ""),
        domain_config=domain_config
    )

    use_case.create_project(project)

    return jsonify({
        "id": project.id,
        "name": project.name,
        "status": "created"
    }), 201

@projects_bp.route("/<project_id>", methods=["GET"])
@require_auth
@inject
def get_project(
    project_id: str,
    use_case: ManageProjectUseCase = Provide[Container.manage_project_use_case]
):
    project = use_case.get_project(project_id)
    if not project:
        return jsonify({"error": "Project not found"}), 404

    return jsonify({
        "id": project.id,
        "name": project.name,
        "description": project.description,
        "domain_config": {
            "domain_name": project.domain_config.domain_name,
            "model_type": project.domain_config.model_type,
            "model_weights_path": project.domain_config.model_weights_path,
            "camera_protocol": project.domain_config.camera_protocol
        }
    })

@projects_bp.route("/<project_id>/model", methods=["PUT"])
@require_admin
@inject
def update_model(project_id: str, use_case: ManageProjectUseCase = Provide[Container.manage_project_use_case]):
    project = use_case.get_project(project_id)
    if not project:
        return jsonify({"error": "Project not found."}), 404
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": "A model configuration is required."}), 400
    name, model = body.get("domain_name"), body.get("model_type")
    if not isinstance(name, str) or not 0 < len(name.strip()) <= 120 or model != "yolo":
        return jsonify({"error": "Provide a domain name and a YOLO model configuration."}), 400
    path = weights_path(body.get("model_weights_path"))
    project.domain_config.domain_name = name.strip()
    project.domain_config.model_type = model
    project.domain_config.model_weights_path = path
    use_case.update_project(project)
    return jsonify({"saved": True})

@projects_bp.route("", methods=["GET"])
@require_auth
@inject
def list_projects(
    use_case: ManageProjectUseCase = Provide[Container.manage_project_use_case]
):
    projects = use_case.list_projects()
    return jsonify([{
        "id": p.id,
        "name": p.name,
        "description": p.description,
        "status": p.status,
        "domain": p.domain_config.domain_name if hasattr(p, "domain_config") else "Custom"
    } for p in projects])

@projects_bp.route("/<project_id>/qa_config", methods=["GET"])
@require_auth
@inject
def get_qa_config(
    project_id: str,
    use_case: ManageProjectUseCase = Provide[Container.manage_project_use_case]
):
    project = use_case.get_project(project_id)
    if not project:
        return jsonify({"error": "Project not found"}), 404

    result = []
    for k, v in project.domain_config.tolerance_thresholds.items():
        result.append({
            "id": k,
            "name": k.capitalize(),
            "nominal": str(v.nominal),
            "upper": f"+{v.upper}" if v.upper > 0 else str(v.upper),
            "lower": str(v.lower),
            "unit": "mm",
            "colorCheck": False
        })
    return jsonify(result)

@projects_bp.route("/<project_id>/qa_config", methods=["POST", "PUT"])
@require_auth
@inject
def update_qa_config(
    project_id: str,
    use_case: ManageProjectUseCase = Provide[Container.manage_project_use_case]
):
    data = request.json or []
    project = use_case.get_project(project_id)
    if not project:
        return jsonify({"error": "Project not found"}), 404

    tolerances = {}
    for item in data:
        tid = item.get("id")
        if not tid:
            continue
        try:
            nominal = float(item.get("nominal", 0))
            upper_str = str(item.get("upper", "0")).replace('+', '')
            upper = float(upper_str)
            lower_str = str(item.get("lower", "0")).replace('+', '')
            lower = float(lower_str)
        except ValueError:
            nominal, upper, lower = 0.0, 0.0, 0.0

        tolerances[tid] = ToleranceBand(nominal=nominal, upper=upper, lower=lower)

    project.domain_config.tolerance_thresholds = tolerances
    use_case.update_project(project)

    return jsonify(data)

@projects_bp.route("/<project_id>/measurements", methods=["GET"])
@require_auth
@inject
def get_measurements(
    project_id: str,
    use_case: ManageProjectUseCase = Provide[Container.manage_project_use_case]
):
    project = use_case.get_project(project_id)
    if not project:
        return jsonify({"error": "Project not found"}), 404

    result = []
    for i, rule in enumerate(project.domain_config.measurement_rules):
        rule_type = "Distance"
        if rule.geometry == MeasurementGeometry.ANGLE:
            rule_type = "Angle"

        result.append({
            "id": i + 1,
            "type": rule_type,
            "source": rule.source_class,
            "target": rule.target_class or "",
            "expected": "N/A"
        })
    return jsonify(result)

@projects_bp.route("/<project_id>/measurements", methods=["POST", "PUT"])
@require_auth
@inject
def update_measurements(
    project_id: str,
    use_case: ManageProjectUseCase = Provide[Container.manage_project_use_case]
):
    data = request.json or []
    project = use_case.get_project(project_id)
    if not project:
        return jsonify({"error": "Project not found"}), 404

    rules = []
    for item in data:
        rule_type = item.get("type", "Distance")
        geom = MeasurementGeometry.CENTROID_DISTANCE
        if rule_type == "Angle":
            geom = MeasurementGeometry.ANGLE

        rules.append(MeasurementRule(
            name=f"Rule {item.get('id', '')}",
            source_class=item.get("source", ""),
            target_class=item.get("target", ""),
            geometry=geom
        ))
    project.domain_config.measurement_rules = rules
    use_case.update_project(project)
    return jsonify(data)

@projects_bp.route("/<project_id>/filter_nodes", methods=["GET"])
@require_auth
@inject
def get_filter_nodes(
    project_id: str,
    use_case: ManageProjectUseCase = Provide[Container.manage_project_use_case]
):
    project = use_case.get_project(project_id)
    if not project:
        return jsonify({"error": "Project not found"}), 404

    pipeline = project.domain_config.preprocessing_pipeline
    result = []
    for i, step in enumerate(pipeline):
        result.append({
            "id": i + 1,
            "type": step.filter_name,
            "active": True,
            "params": step.params
        })
    return jsonify(result)

@projects_bp.route("/<project_id>/filter_nodes", methods=["POST", "PUT"])
@require_auth
@inject
def update_filter_nodes(
    project_id: str,
    use_case: ManageProjectUseCase = Provide[Container.manage_project_use_case]
):
    data = request.json or []
    project = use_case.get_project(project_id)
    if not project:
        return jsonify({"error": "Project not found"}), 404

    pipeline = []
    for item in data:
        pipeline.append(FilterStep(
            filter_name=item.get("type", "Unknown"),
            params=item.get("params", {})
        ))
    project.domain_config.preprocessing_pipeline = pipeline
    use_case.update_project(project)
    return jsonify(data)

@projects_bp.route("/<project_id>", methods=["DELETE"])
@require_auth
@inject
def delete_project(
    project_id: str,
    use_case: ManageProjectUseCase = Provide[Container.manage_project_use_case]
):
    use_case.delete_project(project_id)
    return jsonify({"success": True})

@projects_bp.route("/<project_id>/toggle", methods=["POST"])
@require_auth
@inject
def toggle_project_status(
    project_id: str,
    use_case: ManageProjectUseCase = Provide[Container.manage_project_use_case]
):
    project = use_case.get_project(project_id)
    if not project:
        return jsonify({"error": "Project not found"}), 404

    project.status = "Running" if project.status == "Paused" else "Paused"
    use_case.update_project(project)

    return jsonify({"id": project_id, "status": project.status})

@projects_bp.route("/<project_id>/cameras", methods=["GET"])
@require_auth
@inject
def get_cameras(
    project_id: str,
    use_case: ManageProjectUseCase = Provide[Container.manage_project_use_case]
):
    project = use_case.get_project(project_id)
    if not project:
        return jsonify({"error": "Project not found."}), 404
    config = project.domain_config
    if config.camera_connection in {"", "0"}:
        return jsonify([])
    return jsonify([{"id": "project-source", "name": "Configured camera", "protocol": config.camera_protocol,
                     "status": "Configured"}])

@projects_bp.route("/<project_id>/cameras/params", methods=["GET"])
@require_auth
@inject
def get_camera_params(
    project_id: str,
    db: Database[dict[str, Any]] = Provide[Container.db],
):
    project = db.projects.find_one({"id": project_id}, {"camera_params": 1})
    if project is None:
        return jsonify({"error": "Project not found."}), 404
    return jsonify(project.get("camera_params", {}))

@projects_bp.route("/<project_id>/cameras/params", methods=["POST", "PUT"])
@require_auth
@inject
def update_camera_params(
    project_id: str,
    db: Database[dict[str, Any]] = Provide[Container.db],
):
    data = request.get_json(silent=True)
    limits = {"exposureTime": (100, 5000), "sensorGain": (1, 10), "digitalContrast": (0, 100), "whiteBalanceRed": (0, 3)}
    if not isinstance(data, dict) or set(data) != limits.keys() or any(
        type(value) not in (int, float) or not limits[key][0] <= value <= limits[key][1]
        for key, value in data.items()
    ):
        return jsonify({"error": "Camera settings must be numeric and within the supported ranges."}), 400
    if not db.projects.update_one({"id": project_id}, {"$set": {"camera_params": data}}).matched_count:
        return jsonify({"error": "Project not found."}), 404
    return jsonify(data)
