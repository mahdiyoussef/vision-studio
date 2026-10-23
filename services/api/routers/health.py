from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from services.api.database import get_db
from services.api.schemas import DatasetHealthResponse
from services.api.services.dataset_health import compute_health

router = APIRouter(tags=["Dataset Health"])


@router.get("/projects/{project_id}/health", response_model=DatasetHealthResponse)
async def dataset_health(project_id: str, db: AsyncSession = Depends(get_db)):
    try:
        data = await compute_health(project_id, db)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return data
