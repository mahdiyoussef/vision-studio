from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update

from services.api.database import get_db
from services.api.models import LintFlagRecord
from services.api.schemas import DatasetHealthResponse, LintReportResponse, LintFlagResponse
from services.api.services.dataset_health import compute_health
from services.api.services.annotation_linter import run_project_linter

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
    try:
        report = await run_project_linter(project_id, db)
        return report
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Linter failed: {str(e)}")


@router.patch("/projects/{project_id}/lint/{flag_id}/dismiss", response_model=LintFlagResponse)
async def dismiss_lint_flag(project_id: str, flag_id: str, db: AsyncSession = Depends(get_db)):
    """Marks a lint issue as dismissed/reviewed."""
    q = select(LintFlagRecord).where(LintFlagRecord.id == flag_id, LintFlagRecord.project_id == project_id)
    res = await db.execute(q)
    record = res.scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=404, detail="Lint flag not found")

    record.dismissed = True
    await db.commit()
    await db.refresh(record)
    return record
