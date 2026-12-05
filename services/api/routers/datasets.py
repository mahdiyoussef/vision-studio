from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from services.api.database import get_db
from services.api.models import DatasetVersion, Project
from services.api.schemas import DatasetVersionCreate, DatasetVersionResponse
from services.api.services.dataset_version_service import (
    create_dataset_version,
    restore_dataset_version,
    diff_dataset_versions,
)

router = APIRouter(tags=["Dataset Versions"])


@router.post("/projects/{project_id}/dataset-versions", response_model=DatasetVersionResponse, status_code=status.HTTP_201_CREATED)
async def snapshot_dataset(project_id: str, body: DatasetVersionCreate, db: AsyncSession = Depends(get_db)):
    stmt = select(Project).where(Project.id == project_id)
    res = await db.execute(stmt)
    if not res.scalars().first():
        raise HTTPException(status_code=404, detail="Project not found")
    try:
        row = await create_dataset_version(project_id, body.description, body.train_ratio, db, body.holdout_ratio)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return DatasetVersionResponse.model_validate(row)


@router.get("/projects/{project_id}/dataset-versions", response_model=List[DatasetVersionResponse])
async def list_dataset_versions(project_id: str, db: AsyncSession = Depends(get_db)):
    stmt = select(DatasetVersion).where(DatasetVersion.project_id == project_id).order_by(DatasetVersion.version.desc())
    res = await db.execute(stmt)
    rows = res.scalars().all()
    return [DatasetVersionResponse.model_validate(r) for r in rows]


@router.get("/dataset-versions/{version_id}", response_model=DatasetVersionResponse)
async def get_dataset_version(version_id: str, db: AsyncSession = Depends(get_db)):
    stmt = select(DatasetVersion).where(DatasetVersion.id == version_id)
    res = await db.execute(stmt)
    row = res.scalars().first()
    if not row:
        raise HTTPException(status_code=404, detail="Dataset version not found")
    return DatasetVersionResponse.model_validate(row)


@router.get("/dataset-versions/{version_id}/manifest")
async def get_dataset_version_manifest(version_id: str, db: AsyncSession = Depends(get_db)):
    stmt = select(DatasetVersion).where(DatasetVersion.id == version_id)
    res = await db.execute(stmt)
    row = res.scalars().first()
    if not row:
        raise HTTPException(status_code=404, detail="Dataset version not found")
    return {"sha256": row.sha256, "version": row.version, "manifest": row.manifest}


@router.post("/dataset-versions/{version_id}/restore", response_model=DatasetVersionResponse)
async def restore_version(version_id: str, db: AsyncSession = Depends(get_db)):
    try:
        row = await restore_dataset_version(version_id, db)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return DatasetVersionResponse.model_validate(row)


@router.get("/dataset-versions/{v1_id}/diff/{v2_id}")
async def get_dataset_version_diff(v1_id: str, v2_id: str, db: AsyncSession = Depends(get_db)):
    """Computes semantic delta between two dataset versions (F3)."""
    try:
        diff = await diff_dataset_versions(v1_id, v2_id, db)
        return diff
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

