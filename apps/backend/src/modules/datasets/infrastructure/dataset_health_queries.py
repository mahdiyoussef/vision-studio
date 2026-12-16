from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload

from apps.backend.src.shared.models import MediaAsset, Project


async def load_health_inputs(project_id: str, db: AsyncSession):
    proj_stmt = select(Project).where(Project.id == project_id).options(selectinload(Project.classes))
    project = (await db.execute(proj_stmt)).scalars().first()
    if not project:
        raise ValueError("Project not found")
    media_stmt = (
        select(MediaAsset)
        .where(MediaAsset.project_id == project_id)
        .options(selectinload(MediaAsset.annotations))
        .order_by(MediaAsset.created_at.desc())
    )
    media_list = (await db.execute(media_stmt)).scalars().all()
    return project.classes, media_list
