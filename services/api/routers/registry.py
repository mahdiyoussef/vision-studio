from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func

from services.api.database import get_db
from services.api.models import ModelVersion, Project, TrainingRun
from services.api.schemas import (
    ModelVersionCreate,
    ModelVersionResponse,
    ModelStageUpdate,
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
