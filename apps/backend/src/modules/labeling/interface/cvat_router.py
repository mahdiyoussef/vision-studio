import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, SecretStr
from apps.backend.src.database.session import get_db
from apps.backend.src.shared.models import Project
from apps.backend.src.shared.schemas import InputModel
from apps.backend.src.modules.labeling.infrastructure.cvat_client import CvatClient, CvatError, annotation_digest, task_preview
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/projects/{project_id}/cvat", tags=["CVAT"])


class CvatTaskRequest(InputModel):
    server: str = Field(max_length=500)
    token: SecretStr = Field(min_length=1, max_length=1000)
    task_id: int = Field(gt=0, le=2**31 - 1)


class CvatRevisionRequest(CvatTaskRequest):
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")


async def project_connection(project_id: str, body: CvatTaskRequest, db: AsyncSession):
    if await db.scalar(select(Project.id).where(Project.id == project_id)) is None:
        raise HTTPException(404, "Project not found.")
    return CvatClient(body.server, body.token.get_secret_value())


@router.post("/task")
async def load_cvat_task(project_id: str, body: CvatTaskRequest, db: Annotated[AsyncSession, Depends(get_db)]):
    try:
        client = await project_connection(project_id, body, db)
        return await asyncio.to_thread(task_preview, client, body.task_id)
    except CvatError as exc:
        raise HTTPException(422, str(exc)) from None
    except (AttributeError, KeyError, TypeError, ValueError):
        raise HTTPException(502, "CVAT returned an invalid annotation task.") from None


@router.post("/check-revision")
async def check_cvat_revision(project_id: str, body: CvatRevisionRequest, db: Annotated[AsyncSession, Depends(get_db)]):
    try:
        client = await project_connection(project_id, body, db)
        remote = await asyncio.to_thread(client.get, f"tasks/{body.task_id}/annotations/")
    except CvatError as exc:
        raise HTTPException(422, str(exc)) from None
    if annotation_digest(remote) != body.revision:
        raise HTTPException(409, "CVAT annotations changed. Reload the task and preview the frame again.")
    return {"revision": body.revision}
