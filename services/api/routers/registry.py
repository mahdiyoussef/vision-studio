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
