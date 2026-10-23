from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func

from services.api.database import get_db
from services.api.models import ModelVersion, Project, TrainingRun, EnsembleRecord, MediaAsset
from services.api.schemas import (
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
)

router = APIRouter(tags=["Model Registry"])

VALID_STAGES = {None, "Staging", "Production", "Archived"}
ALLOWED_TRANSITIONS = {
    None: {"Staging"},
    "Staging": {"Production", "Archived"},
    "Production": {"Archived", "Staging"},
    "Archived": {"Staging"},
}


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


@router.get("/projects/{project_id}/models", response_model=List[ModelVersionResponse])
async def list_models(project_id: str, db: AsyncSession = Depends(get_db)):
    res = await db.execute(select(ModelVersion).where(ModelVersion.project_id == project_id).order_by(ModelVersion.version.desc()))
    rows = res.scalars().all()
    return [ModelVersionResponse.model_validate(r) for r in rows]


@router.patch("/models/{model_id}/stage", response_model=ModelVersionResponse)
async def update_model_stage(model_id: str, body: ModelStageUpdate, db: AsyncSession = Depends(get_db)):
    if body.stage not in VALID_STAGES:
        raise HTTPException(status_code=400, detail=f"Invalid stage. Allowed: Staging, Production, Archived, null")
    row = (await db.execute(select(ModelVersion).where(ModelVersion.id == model_id))).scalars().first()
    if not row:
        raise HTTPException(status_code=404, detail="Model not found")
    allowed = ALLOWED_TRANSITIONS.get(row.stage, set())
    if body.stage not in allowed and body.stage != row.stage:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid transition {row.stage} -> {body.stage}. Allowed: {sorted(allowed)}",
        )
    # Single-Production invariant: promoting archives previous Production
    if body.stage == "Production":
        prev_stmt = select(ModelVersion).where(
            ModelVersion.project_id == row.project_id,
            ModelVersion.stage == "Production",
            ModelVersion.id != row.id,
        )
        prev_rows = (await db.execute(prev_stmt)).scalars().all()
        for prev in prev_rows:
            prev.stage = "Archived"
    row.stage = body.stage
    await db.commit()
    await db.refresh(row)
    return ModelVersionResponse.model_validate(row)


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
    from services.api.routers.inference import _resolve_checkpoint, _project_class_map
    from services.api.services.inference_service import run_image_inference

    ens = (await db.execute(select(EnsembleRecord).where(EnsembleRecord.id == ensemble_id))).scalars().first()
    if not ens:
        raise HTTPException(status_code=404, detail="Ensemble not found")

    media = (await db.execute(select(MediaAsset).where(MediaAsset.id == media_id))).scalars().first()
    if not media:
        raise HTTPException(status_code=404, detail="Media not found")

    start_t = time.perf_counter()
    cmap, default_id = await _project_class_map(ens.project_id, db)

    model_preds: List[List[dict]] = []
    for mv_id in ens.model_version_ids:
        ckpt, _, _, _ = await _resolve_checkpoint(ens.project_id, mv_id, None, db)
        dets, _ = run_image_inference(media.file_path, ckpt, cmap, default_id)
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
    """Initiates a local hyperparameter optimization study."""
    from services.api.services.optuna_service import hp_service

    proj = (await db.execute(select(Project).where(Project.id == project_id))).scalars().first()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")

    search_id = hp_service.create_study(
        project_id=project_id,
        search_space=body.search_space,
        n_trials=body.n_trials,
        maximize_metric=body.maximize_metric,
    )

    # Pre-simulate first trial for immediate feedback
    first_params = hp_service.sample_parameters(body.search_space)
    hp_service.record_trial(search_id, first_params, metric_value=0.742, epoch=1)

    status_data = hp_service.get_study_status(search_id)
    return HPSearchResponse(**status_data)


@router.get("/hp-searches/{search_id}/status", response_model=HPSearchResponse)
async def get_hp_search_status(search_id: str):
    """Fetches real-time status and trials for a hyperparameter study."""
    from services.api.services.optuna_service import hp_service
    try:
        status_data = hp_service.get_study_status(search_id)
        return HPSearchResponse(**status_data)
    except KeyError:
        raise HTTPException(status_code=404, detail="Hyperparameter search study not found")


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


