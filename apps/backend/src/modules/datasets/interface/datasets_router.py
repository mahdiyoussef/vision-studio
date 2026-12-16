from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from apps.backend.src.database.session import get_db
from apps.backend.src.shared.models import DatasetSlice, DatasetVersion, Project
from apps.backend.src.shared.schemas import (
    DatasetSliceCreate,
    DatasetSliceResponse,
    DatasetVersionCreate,
    DatasetVersionResponse,
)
from apps.backend.src.modules.datasets.application.dataset_version_service import (
    build_dataset_datasheet,
    create_dataset_version,
    restore_dataset_version,
    diff_dataset_versions,
    dataset_slice_hash,
    filter_dataset_slice,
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


@router.post("/projects/{project_id}/dataset-versions/{version_id}/slices", response_model=DatasetSliceResponse)
async def create_dataset_slice(
    project_id: str,
    version_id: str,
    body: DatasetSliceCreate,
    db: AsyncSession = Depends(get_db),
):
    version = await db.get(DatasetVersion, version_id)
    if version is None or version.project_id != project_id:
        raise HTTPException(404, "Dataset version not found in this project.")
    filters = body.model_dump(exclude={"name"}, exclude_none=True)
    media_ids = filter_dataset_slice(version.manifest, filters)
    if not media_ids:
        raise HTTPException(422, "This filter matches no images in the snapshot.")
    canonical_hash = dataset_slice_hash(version_id, filters, media_ids)
    existing = await db.scalar(
        select(DatasetSlice).where(
            DatasetSlice.project_id == project_id,
            DatasetSlice.dataset_version_id == version_id,
            DatasetSlice.sha256 == canonical_hash,
        )
    )
    if existing is not None:
        await db.commit()
        return existing
    slice_row = DatasetSlice(
        project_id=project_id,
        dataset_version_id=version_id,
        name=body.name,
        filters=filters,
        media_ids=media_ids,
        sha256=canonical_hash,
    )
    db.add(slice_row)
    await db.commit()
    await db.refresh(slice_row)
    return slice_row


@router.get("/projects/{project_id}/dataset-slices", response_model=List[DatasetSliceResponse])
async def list_dataset_slices(project_id: str, db: AsyncSession = Depends(get_db)):
    if await db.scalar(select(Project.id).where(Project.id == project_id)) is None:
        raise HTTPException(404, "Project not found.")
    rows = (await db.scalars(
        select(DatasetSlice)
        .where(DatasetSlice.project_id == project_id)
        .order_by(DatasetSlice.created_at.desc(), DatasetSlice.id.desc())
    )).all()
    return rows


@router.get("/dataset-slices/{slice_id}/membership")
async def dataset_slice_membership(slice_id: str, db: AsyncSession = Depends(get_db)):
    slice_row = await db.get(DatasetSlice, slice_id)
    if slice_row is None:
        raise HTTPException(404, "Dataset slice not found.")
    current = await db.get(DatasetVersion, slice_row.dataset_version_id)
    if current is None:
        raise HTTPException(404, "The slice's dataset version is unavailable.")
    newest = await db.scalar(
        select(DatasetVersion)
        .where(DatasetVersion.project_id == slice_row.project_id)
        .order_by(DatasetVersion.version.desc())
        .limit(1)
    )
    current_ids = set(filter_dataset_slice(current.manifest, slice_row.filters))
    newest_ids = set(filter_dataset_slice(newest.manifest, slice_row.filters)) if newest else set()
    return {
        "slice_id": slice_row.id,
        "name": slice_row.name,
        "base_version_id": current.id,
        "base_version": current.version,
        "newest_version_id": newest.id if newest else None,
        "newest_version": newest.version if newest else None,
        "base_media_ids": sorted(current_ids),
        "newest_media_ids": sorted(newest_ids),
        "added_media_ids": sorted(newest_ids - current_ids),
        "removed_media_ids": sorted(current_ids - newest_ids),
    }


@router.get("/dataset-versions/{v1_id}/diff/{v2_id}")
async def get_dataset_version_diff(v1_id: str, v2_id: str, db: AsyncSession = Depends(get_db)):
    """Computes semantic delta between two dataset versions (F3)."""
    try:
        diff = await diff_dataset_versions(v1_id, v2_id, db)
        return diff
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/dataset-versions/{version_id}/datasheet")
async def get_dataset_datasheet(version_id: str, db: AsyncSession = Depends(get_db)):
    """Generate a reproducible datasheet report for a frozen dataset version."""
    try:
        version = await restore_dataset_version(version_id, db)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    project = await db.get(Project, version.project_id)
    return build_dataset_datasheet(version, project)


@router.get("/projects/{project_id}/active-learning/queue")
async def get_active_learning_queue(
    project_id: str,
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
):
    """Rank unlabeled images for active-learning review without auto-approving proposals."""
    from apps.backend.src.modules.datasets.application.active_learning_service import ActiveLearningService

    if await db.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found")
    bounded_limit = max(1, min(limit, 200))
    candidates = await ActiveLearningService().rank_candidates(db, project_id, limit=bounded_limit)
    return {"project_id": project_id, "count": len(candidates), "candidates": candidates}


@router.post("/projects/{project_id}/workflows/preview")
async def preview_project_workflow(
    project_id: str,
    body: dict,
    db: AsyncSession = Depends(get_db),
):
    """Preview which workflow steps reuse cached hashes vs execute, and list their writes."""
    from pathlib import Path
    from apps.backend.src.modules.system.application.workflow_runner import StepSpec, WorkflowRunner

    if await db.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found")
    requested_steps = body.get("steps") or [
        {"name": "validate", "params": {"project_id": project_id}, "writes": []},
        {"name": "snapshot", "params": {"train_ratio": body.get("train_ratio", 0.8), "holdout_ratio": body.get("holdout_ratio", 0.0)}, "writes": ["dataset_versions"]},
    ]
    state_path = Path("storage/workflows", f"{project_id}.json")
    runner = WorkflowRunner(state_path=state_path)
    specs = [
        StepSpec(name=str(s["name"]), params=dict(s.get("params") or {}), fn=lambda _out: {}, writes=list(s.get("writes") or []))
        for s in requested_steps
    ]
    return runner.run(specs, dry_run=True)

