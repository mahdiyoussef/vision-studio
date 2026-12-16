from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from apps.backend.src.database.session import get_db
from apps.backend.src.shared.models import LintFlagRecord, Project
from apps.backend.src.shared.schemas import DatasetHealthResponse, LintDismissal, LintReportResponse, LintFlagResponse
from apps.backend.src.modules.datasets.application.dataset_health_service import compute_health
from apps.backend.src.modules.labeling.domain.annotation_linter import run_project_linter

router = APIRouter(tags=["Dataset Health & Linting"])


@router.get("/projects/{project_id}/health", response_model=DatasetHealthResponse)
async def dataset_health(project_id: str, db: AsyncSession = Depends(get_db)):
    try:
        data = await compute_health(project_id, db)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return data


@router.post("/projects/{project_id}/lint", response_model=LintReportResponse)
@router.get("/projects/{project_id}/lint", response_model=LintReportResponse)
async def lint_dataset(project_id: str, db: AsyncSession = Depends(get_db)):
    """Runs the annotation quality linter to flag duplicate, tiny, truncated, and bad boxes."""
    if await db.scalar(select(Project.id).where(Project.id == project_id)) is None:
        raise HTTPException(404, "Project not found.")
    return await run_project_linter(project_id, db)


@router.patch("/projects/{project_id}/lint/{flag_id}/dismiss", response_model=LintFlagResponse)
async def dismiss_lint_flag(project_id: str, flag_id: str, body: LintDismissal | None = None, db: AsyncSession = Depends(get_db)):
    """Marks a lint issue as dismissed/reviewed."""
    q = select(LintFlagRecord).where(LintFlagRecord.id == flag_id, LintFlagRecord.project_id == project_id)
    res = await db.execute(q)
    record = res.scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=404, detail="Lint flag not found")

    if body is not None and not body.reason.strip():
        raise HTTPException(422, "Enter a dismissal reason.")
    record.dismissed = True
    if body is not None:
        record.dismissal_reason = body.reason.strip()
    await db.commit()
    await db.refresh(record)
    return record
