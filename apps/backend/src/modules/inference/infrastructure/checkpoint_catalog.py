from typing import Optional

from apps.backend.src.modules.training.infrastructure.ml_execution import (
    MLUnavailable,
    require_real_run,
)
from apps.backend.src.shared.models import (
    ModelVersion,
    Project,
    TrainingRun,
)
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload


async def resolve_checkpoint(project_id: str, model_version_id: Optional[str], training_run_id: Optional[str], db: AsyncSession):
    if model_version_id and training_run_id:
        raise HTTPException(400, "Choose either a registered model or a training run.")
    if model_version_id:
        model = await db.get(ModelVersion, model_version_id)
        if model is None or model.project_id != project_id:
            raise HTTPException(status_code=404, detail="Model version not found in this project")
    elif not training_run_id:
        model = (await db.execute(
            select(ModelVersion).where(ModelVersion.project_id == project_id, ModelVersion.stage == "Production")
            .order_by(ModelVersion.version.desc()).limit(1)
        )).scalars().first()
    else:
        model = None

    if model:
        run = await db.get(TrainingRun, model.training_run_id)
    elif training_run_id:
        run = await db.get(TrainingRun, training_run_id)
        if run is None or run.project_id != project_id:
            raise HTTPException(status_code=404, detail="Training run not found in this project")
    else:
        run = (await db.execute(
            select(TrainingRun).where(
                TrainingRun.project_id == project_id, TrainingRun.status == "completed",
                TrainingRun.execution_mode == "real",
            ).order_by(TrainingRun.created_at.desc()).limit(1)
        )).scalars().first()

    return _verified_checkpoint(run), project_id, model.id if model else None, run.id


def _verified_checkpoint(run) -> str:
    try:
        return str(require_real_run(run))
    except MLUnavailable as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


async def project_class_map(project_id: str, db: AsyncSession):
    proj = (await db.execute(select(Project).where(Project.id == project_id).options(selectinload(Project.classes)))).scalars().first()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")
    cmap = {c.id: c.name for c in proj.classes}
    default_id = proj.classes[0].id if proj.classes else None
    return cmap, default_id
