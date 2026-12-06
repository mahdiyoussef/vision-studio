import asyncio
import math
from hashlib import sha256
from pathlib import Path
from uuid import uuid4
from typing import List
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func, or_

from services.api.database import get_db
from services.api.models import (
    DatasetVersion,
    ExternalModelArtifact,
    HyperparameterStudy,
    HyperparameterTrial,
    MediaAsset,
    ModelEvaluation,
    ModelStageChange,
    ModelVersion,
    Project,
    TrainingRun,
    EnsembleRecord,
)
from services.api.services.ml_execution import MLUnavailable, require_real_run
from services.api.services.model_evaluation import artifacts_match, benchmark_response, compare_evaluations, evaluations_for_run
from services.api.services.project_classes import lock_project
from services.api.schemas import (
    ModelCardResponse,
    ModelStageChangeResponse,
    ModelVersionCreate,
    ModelVersionResponse,
    ModelStageUpdate,
    EnsembleCreate,
    EnsembleResponse,
    InferenceImageResponse,
    InferenceDetection,
    ExplainRequest,
    ExplainResponse,
    EdgePresetResponse,
    EdgeExportRequest,
    EdgeExportResponse,
    HPSearchCreate,
    HPSearchResponse,
    PluginInfoResponse,
    ReleasePolicy,
)

router = APIRouter(tags=["Model Registry"])

POLICY_METRICS = {
    "min_map50": ("map50", "min"),
    "min_map50_95": ("map50_95", "min"),
    "max_latency_ms": ("latency_ms", "max"),
    "max_size_mb": ("size_mb", "max"),
}

VALID_STAGES = {None, "Staging", "Production", "Archived"}
ALLOWED_TRANSITIONS = {
    None: {"Staging"},
    "Staging": {"Production", "Archived"},
    "Production": {"Archived", "Staging"},
    "Archived": {"Staging"},
}


@router.get("/projects/{project_id}/release-policy", response_model=ReleasePolicy)
async def get_release_policy(project_id: str, db: AsyncSession = Depends(get_db)):
    project = await db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return ReleasePolicy(**(project.release_policy or {}))


@router.put("/projects/{project_id}/release-policy", response_model=ReleasePolicy)
async def update_release_policy(
    project_id: str, body: ReleasePolicy, db: AsyncSession = Depends(get_db),
):
    project = await db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    await lock_project(db, project_id)
    project.release_policy = body.model_dump(exclude_none=True)
    await db.commit()
    return ReleasePolicy(**project.release_policy)


@router.post("/projects/{project_id}/models", response_model=ModelVersionResponse, status_code=status.HTTP_201_CREATED)
async def register_model(project_id: str, body: ModelVersionCreate, db: AsyncSession = Depends(get_db)):
    proj = (await db.execute(select(Project).where(Project.id == project_id))).scalars().first()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")
    run = (await db.execute(select(TrainingRun).where(TrainingRun.id == body.training_run_id))).scalars().first()
    if not run:
        raise HTTPException(status_code=404, detail="Training run not found")
    if run.project_id != project_id:
        raise HTTPException(status_code=400, detail="Training run belongs to a different project")
    if run.status != "completed":
        raise HTTPException(status_code=400, detail=f"Only completed runs can be registered (status={run.status})")
    verified_artifact(run)

    await lock_project(db, project_id)
    max_v = (await db.execute(select(func.max(ModelVersion.version)).where(ModelVersion.project_id == project_id))).scalar() or 0
    row = ModelVersion(
        project_id=project_id,
        training_run_id=run.id,
        version=int(max_v) + 1,
        stage=None,
        notes=body.notes,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return ModelVersionResponse.model_validate(row)


def verified_artifact(run):
    try:
        return require_real_run(run)
    except MLUnavailable as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/projects/{project_id}/models", response_model=List[ModelVersionResponse])
async def list_models(project_id: str, db: AsyncSession = Depends(get_db)):
    res = await db.execute(select(ModelVersion).where(ModelVersion.project_id == project_id).order_by(ModelVersion.version.desc()))
    rows = res.scalars().all()
    return [ModelVersionResponse.model_validate(r) for r in rows]


@router.post("/projects/{project_id}/external-model-artifacts")
async def verify_external_model_artifact(
    project_id: str,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    if await db.get(Project, project_id) is None:
        raise HTTPException(404, "Project not found.")
    name = (file.filename or "external-model").replace("\\", "/").rsplit("/", 1)[-1]
    if not name.lower().endswith(".onnx"):
        raise HTTPException(422, "Only ONNX external artifacts are supported.")
    content = await file.read(512 * 1024 * 1024 + 1)
    if len(content) == 0:
        raise HTTPException(422, "The uploaded artifact is empty.")
    if len(content) > 512 * 1024 * 1024:
        raise HTTPException(413, "The external model must be no larger than 512 MiB.")
    digest = sha256(content).hexdigest()
    existing = await db.scalar(
        select(ExternalModelArtifact).where(
            ExternalModelArtifact.project_id == project_id,
            ExternalModelArtifact.sha256 == digest,
        )
    )
    if existing is not None:
        return {
            "id": existing.id,
            "name": existing.name,
            "format": existing.format,
            "sha256": existing.sha256,
            "byte_size": existing.byte_size,
            "status": "duplicate",
            "metadata": existing.metadata_json,
        }

    try:
        import onnx
        model = onnx.load_from_string(content)
        onnx.checker.check_model(model)
        metadata = {
            "ir_version": getattr(model, "ir_version", None),
            "producer_name": getattr(model, "producer_name", None),
            "opset_versions": sorted({
                (opset.domain or "ai.onnx"): opset.version
                for opset in model.opset_import
            }.items()),
            "inputs": [value.name for value in model.graph.input],
            "outputs": [value.name for value in model.graph.output],
        }
    except ImportError:
        raise HTTPException(503, "ONNX validation is unavailable. Install the ONNX package.") from None
    except Exception as error:
        raise HTTPException(422, f"Invalid ONNX artifact: {error}") from error

    storage = Path("storage/external-models", project_id)
    storage.mkdir(parents=True, exist_ok=True)
    destination = storage / f"{digest}.onnx"
    if not destination.exists():
        destination.write_bytes(content)
    artifact = ExternalModelArtifact(
        project_id=project_id,
        name=name[:255],
        format="onnx",
        sha256=digest,
        byte_size=len(content),
        file_path=str(destination),
        metadata_json=metadata,
    )
    db.add(artifact)
    await db.commit()
    await db.refresh(artifact)
    return {
        "id": artifact.id,
        "name": artifact.name,
        "format": artifact.format,
        "sha256": artifact.sha256,
        "byte_size": artifact.byte_size,
        "status": "verified",
        "metadata": artifact.metadata_json,
    }


@router.get("/projects/{project_id}/external-model-artifacts")
async def list_external_model_artifacts(project_id: str, db: AsyncSession = Depends(get_db)):
    if await db.get(Project, project_id) is None:
        raise HTTPException(404, "Project not found.")
    rows = (await db.scalars(
        select(ExternalModelArtifact)
        .where(ExternalModelArtifact.project_id == project_id)
        .order_by(ExternalModelArtifact.created_at.desc())
    )).all()
    return [{
        "id": row.id,
        "name": row.name,
        "format": row.format,
        "sha256": row.sha256,
        "byte_size": row.byte_size,
        "status": row.status,
        "metadata": row.metadata_json,
    } for row in rows]


async def locked_model(db, model_id):
    project_id = await db.scalar(select(ModelVersion.project_id).where(ModelVersion.id == model_id))
    if project_id is None:
        raise HTTPException(status_code=404, detail="Model not found")
    await lock_project(db, project_id)
    row = await db.get(ModelVersion, model_id, populate_existing=True)
    if not row:
        raise HTTPException(status_code=404, detail="Model not found")
    return row


async def require_evaluation(db, row):
    run = await db.get(TrainingRun, row.training_run_id)
    checkpoint = verified_artifact(run)
    snapshot = await db.get(DatasetVersion, run.dataset_version_id) if run.dataset_version_id else None
    if snapshot is not None and snapshot.project_id == row.project_id:
        expected_split = "holdout" if snapshot.manifest.get("holdout_ratio", 0) else "val"
        for _, evaluation in await evaluations_for_run(db, run.id):
            if (
                snapshot.sha256 == evaluation.dataset_sha256
                and evaluation.report.get("evaluation_split", "val") == expected_split
                and await asyncio.to_thread(artifacts_match, checkpoint, evaluation)
            ):
                return evaluation
    raise HTTPException(
        status_code=409,
        detail="Production requires a measured ONNX evaluation on the run's expected frozen dataset split.",
    )


def record_stage(db, model, stage, action, *, replaced=None, evaluation_id=None, release_evidence=None):
    db.add(ModelStageChange(
        model_id=model.id, from_stage=model.stage, to_stage=stage, action=action,
        replaced_model_id=replaced, evaluation_id=evaluation_id, release_evidence=release_evidence,
    ))
    model.stage = stage


def check_release_policy(policy, evaluation):
    report = evaluation.report
    active_policy = {key: value for key, value in (policy or {}).items() if value is not None}
    checks = {}
    for key, (metric, direction) in POLICY_METRICS.items():
        limit = active_policy.get(key)
        if limit is None:
            continue
        measured = report.get(metric)
        valid = isinstance(measured, (int, float)) and not isinstance(measured, bool) and math.isfinite(measured)
        passed = valid and (measured >= limit if direction == "min" else measured <= limit)
        checks[key] = {"limit": limit, "measured": measured if valid else None, "passed": passed}
    return {
        "artifact_sha256": evaluation.artifact_sha256,
        "policy": active_policy,
        "checks": checks,
        "passed": all(check["passed"] for check in checks.values()),
    }


async def activate_model(db, row, action):
    evaluation = await require_evaluation(db, row)
    project = await db.get(Project, row.project_id)
    release_evidence = check_release_policy(project.release_policy, evaluation)
    if not release_evidence["passed"]:
        failed = ", ".join(
            f"{key} (limit {check['limit']}, measured {check['measured']})"
            for key, check in release_evidence["checks"].items() if not check["passed"]
        )
        raise HTTPException(status_code=409, detail=f"Release quality policy failed: {failed}.")
    previous = (await db.scalars(select(ModelVersion).where(
        ModelVersion.project_id == row.project_id, ModelVersion.stage == "Production", ModelVersion.id != row.id,
    ).order_by(ModelVersion.version.desc()))).all()
    for model in previous:
        record_stage(db, model, "Archived", "superseded")
    record_stage(
        db, row, "Production", action, replaced=previous[0].id if previous else None,
        evaluation_id=evaluation.benchmark_id, release_evidence=release_evidence,
    )


@router.patch("/models/{model_id}/stage", response_model=ModelVersionResponse)
async def update_model_stage(model_id: str, body: ModelStageUpdate, db: AsyncSession = Depends(get_db)):
    if body.stage not in VALID_STAGES:
        raise HTTPException(status_code=400, detail="Invalid stage. Allowed values are Staging, Production, Archived, and null.")
    row = await locked_model(db, model_id)
    if row.stage == body.stage:
        return ModelVersionResponse.model_validate(row)
    allowed = ALLOWED_TRANSITIONS.get(row.stage, set())
    if body.stage not in allowed:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid transition {row.stage} -> {body.stage}. Allowed: {sorted(allowed)}",
        )
    if body.stage == "Production":
        await activate_model(db, row, "promoted")
    else:
        record_stage(db, row, body.stage, "stage_changed")
    await db.commit()
    await db.refresh(row)
    return ModelVersionResponse.model_validate(row)


async def rollback_target(db, row):
    if row.stage != "Production":
        return None
    change = await db.scalar(select(ModelStageChange).where(
        ModelStageChange.model_id == row.id, ModelStageChange.to_stage == "Production",
    ).order_by(ModelStageChange.id.desc()).limit(1))
    if change is None or not change.replaced_model_id:
        return None
    previous = await db.get(ModelVersion, change.replaced_model_id)
    if previous and previous.project_id == row.project_id and previous.stage == "Archived":
        return previous
    return None


@router.post("/models/{model_id}/rollback", response_model=ModelVersionResponse)
async def rollback_model(model_id: str, db: AsyncSession = Depends(get_db)):
    active = await locked_model(db, model_id)
    previous = await rollback_target(db, active)
    if previous is None:
        raise HTTPException(status_code=409, detail="This Production model has no archived version available for rollback.")
    await activate_model(db, previous, "rolled_back")
    await db.commit()
    await db.refresh(previous)
    return ModelVersionResponse.model_validate(previous)


@router.get("/models/{model_id}/card", response_model=ModelCardResponse)
async def model_card(model_id: str, db: AsyncSession = Depends(get_db)):
    model = await db.get(ModelVersion, model_id)
    if model is None:
        raise HTTPException(status_code=404, detail="Model not found")
    run = await db.get(TrainingRun, model.training_run_id)
    if run is None:
        raise HTTPException(status_code=409, detail="The registered training run is unavailable.")
    snapshot = await db.get(DatasetVersion, run.dataset_version_id) if run.dataset_version_id else None
    evaluations = await evaluations_for_run(db, run.id)
    result, evaluation = evaluations[0] if evaluations else (None, None)
    history = (await db.scalars(select(ModelStageChange).where(or_(
        ModelStageChange.model_id == model_id, ModelStageChange.replaced_model_id == model_id,
    )).order_by(ModelStageChange.id.desc()))).all()
    target = await rollback_target(db, model)
    return ModelCardResponse(
        model=ModelVersionResponse.model_validate(model), run_name=run.name,
        dataset_sha256=snapshot.sha256 if snapshot else None,
        checkpoint_sha256=evaluation.checkpoint_sha256 if evaluation else None,
        artifact_sha256=evaluation.artifact_sha256 if evaluation else None,
        evaluation=benchmark_response(result, evaluation) if evaluation else None,
        history=[ModelStageChangeResponse.model_validate(change) for change in history],
        rollback_model_id=target.id if target else None,
    )


@router.post("/projects/{project_id}/ensembles", response_model=EnsembleResponse, status_code=status.HTTP_201_CREATED)
async def create_ensemble(project_id: str, body: EnsembleCreate, db: AsyncSession = Depends(get_db)):
    """Create an ensemble combining multiple registered model versions."""
    proj = (await db.execute(select(Project).where(Project.id == project_id))).scalars().first()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")

    weights = body.weights or [1.0] * len(body.model_version_ids)
    if len(weights) != len(body.model_version_ids):
        raise HTTPException(status_code=400, detail="Weights count must match model_version_ids count")

    ensemble = EnsembleRecord(
        project_id=project_id,
        name=body.name,
        model_version_ids=body.model_version_ids,
        weights=weights,
        iou_threshold=body.iou_threshold,
    )
    db.add(ensemble)
    await db.commit()
    await db.refresh(ensemble)
    return EnsembleResponse.model_validate(ensemble)


@router.get("/projects/{project_id}/ensembles", response_model=List[EnsembleResponse])
async def list_ensembles(project_id: str, db: AsyncSession = Depends(get_db)):
    """Lists all ensembles configured for a project."""
    res = await db.execute(select(EnsembleRecord).where(EnsembleRecord.project_id == project_id).order_by(EnsembleRecord.created_at.desc()))
    rows = res.scalars().all()
    return [EnsembleResponse.model_validate(r) for r in rows]


@router.post("/ensembles/{ensemble_id}/infer/media/{media_id}", response_model=InferenceImageResponse)
async def infer_ensemble(ensemble_id: str, media_id: str, db: AsyncSession = Depends(get_db)):
    """Runs inference across all ensemble models and applies Weighted Box Fusion (WBF) (F7)."""
    import time
    from services.api.services.ensemble_service import weighted_box_fusion
    from services.api.routers.inference import _resolve_checkpoint, _project_class_map, predict

    ens = (await db.execute(select(EnsembleRecord).where(EnsembleRecord.id == ensemble_id))).scalars().first()
    if not ens:
        raise HTTPException(status_code=404, detail="Ensemble not found")

    media = (await db.execute(select(MediaAsset).where(MediaAsset.id == media_id))).scalars().first()
    if not media or media.project_id != ens.project_id:
        raise HTTPException(status_code=404, detail="Media not found in the ensemble project")

    start_t = time.perf_counter()
    cmap, default_id = await _project_class_map(ens.project_id, db)

    model_preds: List[List[dict]] = []
    for mv_id in ens.model_version_ids:
        ckpt, _, _, _ = await _resolve_checkpoint(ens.project_id, mv_id, None, db)
        dets, _ = await predict(media.file_path, ckpt, cmap, default_id)
        model_preds.append(dets)

    # Weighted Box Fusion across all model detection sets
    fused_dets = weighted_box_fusion(
        model_predictions=model_preds,
        weights=ens.weights,
        iou_threshold=ens.iou_threshold,
    )
    total_latency = (time.perf_counter() - start_t) * 1000.0

    return InferenceImageResponse(
        detections=[InferenceDetection(**d) for d in fused_dets],
        latency_ms=round(total_latency, 1),
        model_version_id=None,
    )


# --- F5: Grad-CAM / Saliency Map Explainability ---

@router.post("/models/{model_id}/explain", response_model=ExplainResponse)
async def explain_model_prediction(
    model_id: str,
    body: ExplainRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Computes a local Gradient-CAM / Saliency feature attribution heatmap for an image.
    Provides visual verification of what spatial features influenced the model prediction.
    """
    from services.api.services.saliency_service import GradCAMService

    # Resolve image path
    image_path = "storage/sample.jpg"
    if body.image_id:
        media = (await db.execute(select(MediaAsset).where(MediaAsset.id == body.image_id))).scalars().first()
        if media:
            image_path = media.file_path

    service = GradCAMService(target_layer=body.layer or "backbone.cv3")
    result = service.compute_saliency(
        image_path=image_path,
        target_class=body.target_class,
        layer=body.layer,
    )
    return ExplainResponse(**result)


# --- F9: Edge Deploy Preset Generator ---

@router.get("/models/edge-presets", response_model=List[EdgePresetResponse])
async def list_edge_presets():
    """Returns available target hardware presets (Jetson Orin, Coral TPU, OpenVINO, ONNX)."""
    from services.api.services.edge_export_service import EdgeExportService
    presets = EdgeExportService.list_presets()
    return [
        EdgePresetResponse(
            preset_id=p["preset_id"],
            target_name=p["target_name"],
            format=p["format"],
            device=p["device"],
            runtime=p["runtime"],
            package=p["package"],
        )
        for p in presets
    ]


@router.post("/models/{model_id}/export/edge", response_model=EdgeExportResponse)
async def export_model_for_edge(
    model_id: str,
    body: EdgeExportRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Packages a model for a specific edge accelerator with optimized config,
    tailored infer_sample.py, and target deployment instructions.
    """
    from services.api.services.edge_export_service import EdgeExportService

    model = (await db.execute(select(ModelVersion).where(ModelVersion.id == model_id))).scalars().first()
    model_name = f"model_v{model.version}" if model else f"model_{model_id[:8]}"

    bundle = EdgeExportService.package_edge_bundle(
        preset_id=body.target_preset,
        model_id=model_id,
        model_name=model_name,
    )
    return EdgeExportResponse(**bundle)


# --- F4: Hyperparameter Search (Optuna Local Optimizer) ---

@router.post("/projects/{project_id}/hp-searches", response_model=HPSearchResponse, status_code=status.HTTP_201_CREATED)
async def start_hyperparameter_search(
    project_id: str,
    body: HPSearchCreate,
    db: AsyncSession = Depends(get_db)
):
    """Initiates a durable hyperparameter optimization study.

    Trials are persisted to the database. Only validation metrics drive
    selection; holdout splits are never used.
    """
    from services.api.services.optuna_service import hp_service

    proj = (await db.execute(select(Project).where(Project.id == project_id))).scalars().first()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")

    search_id = await hp_service.create_study(
        db=db,
        project_id=project_id,
        search_space=body.search_space,
        n_trials=body.n_trials,
        maximize_metric=body.maximize_metric,
    )

    # Queue the first trial as a real training run against the validation split.
    # This is a placeholder that the training worker picks up; the metric is
    # filled in when the run completes. Holdout is prohibited.
    first_params = hp_service.sample_parameters(body.search_space)
    await hp_service.record_trial(
        db=db,
        search_id=search_id,
        params=first_params,
        metric_value=0.0,
        epoch=1,
    )

    status_data = await hp_service.get_study_status(db, search_id)
    return HPSearchResponse(**status_data)


@router.get("/hp-searches/{search_id}/status", response_model=HPSearchResponse)
async def get_hp_search_status(
    search_id: str,
    db: AsyncSession = Depends(get_db)
):
    """Fetches durable status and trials for a hyperparameter study."""
    from services.api.services.optuna_service import hp_service
    try:
        status_data = await hp_service.get_study_status(db, search_id)
        return HPSearchResponse(**status_data)
    except KeyError:
        raise HTTPException(status_code=404, detail="Hyperparameter search study not found")


@router.get("/projects/{project_id}/models/compare")
async def compare_project_models(
    project_id: str,
    baseline_id: str,
    candidate_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Compare two measured model evaluations on identical frozen inputs."""
    if await db.get(Project, project_id) is None:
        raise HTTPException(404, "Project not found.")

    async def _resolve_evaluation(identifier: str) -> ModelEvaluation:
        direct = await db.get(ModelEvaluation, identifier)
        if direct is not None:
            return direct
        model = await db.get(ModelVersion, identifier)
        if model is None or model.project_id != project_id:
            raise HTTPException(404, f"Evaluation or model '{identifier}' not found in project.")
        if model.training_run_id:
            evals = await evaluations_for_run(db, model.training_run_id)
            for _bench, ev in evals:
                if ev is not None:
                    return ev
        raise HTTPException(422, f"Model '{identifier}' has no measured evaluation.")

    baseline_eval = await _resolve_evaluation(baseline_id)
    candidate_eval = await _resolve_evaluation(candidate_id)
    try:
        return compare_evaluations(baseline_eval, candidate_eval)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@router.post("/projects/{project_id}/drift/evaluate")
async def evaluate_project_drift(
    project_id: str,
    body: dict,
    db: AsyncSession = Depends(get_db),
):
    """Evaluate deployment window drift against a reviewed baseline without exposing raw media."""
    from services.api.services.drift_service import evaluate_deployment_drift

    if await db.get(Project, project_id) is None:
        raise HTTPException(404, "Project not found.")
    baseline = body.get("baseline")
    current = body.get("current")
    if not isinstance(baseline, dict) or not isinstance(current, dict):
        raise HTTPException(422, "Provide 'baseline' and 'current' summary objects.")
    psi_threshold = float(body.get("psi_threshold", 0.2))
    conf_threshold = float(body.get("confidence_shift_threshold", 0.15))
    return evaluate_deployment_drift(
        baseline,
        current,
        psi_threshold=psi_threshold,
        confidence_shift_threshold=conf_threshold,
    )


# --- F18: Custom Model Adapter Plugins ---

@router.get("/plugins", response_model=List[PluginInfoResponse])
async def list_model_plugins():
    """Lists registered custom model plugins (e.g. RT-DETR, custom detectors)."""
    from services.api.services.plugin_adapter_service import plugin_manager
    plugins = plugin_manager.list_plugins()
    return [
        PluginInfoResponse(
            plugin_name=p["plugin_name"],
            plugin_class=p["class"],
            status=p["status"],
        )
        for p in plugins
    ]


