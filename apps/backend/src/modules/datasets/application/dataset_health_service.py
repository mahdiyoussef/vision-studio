from apps.backend.src.modules.datasets.domain.dataset_health import build_health_report
from apps.backend.src.modules.datasets.infrastructure.dataset_health_queries import (
    load_health_inputs,
)
from apps.backend.src.modules.datasets.infrastructure.image_similarity import difference_hash
from sqlalchemy.ext.asyncio import AsyncSession


async def compute_health(project_id: str, db: AsyncSession) -> dict:
    classes, media = await load_health_inputs(project_id, db)
    return build_health_report(classes, media, difference_hash)
