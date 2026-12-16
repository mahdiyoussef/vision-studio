from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from apps.backend.src.database.session import get_db
from apps.backend.src.shared.schemas import DatasetHealthResponse
from apps.backend.src.modules.datasets.application.dataset_health_service import compute_health

router = APIRouter(tags=["Dataset Health & Linting"])


@router.get("/projects/{project_id}/health", response_model=DatasetHealthResponse)
async def dataset_health(project_id: str, db: AsyncSession = Depends(get_db)):
    try:
        data = await compute_health(project_id, db)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return data
