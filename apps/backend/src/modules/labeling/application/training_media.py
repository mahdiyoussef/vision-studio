from apps.backend.src.modules.labeling.application.annotation_revision import annotation_revision
from apps.backend.src.modules.labeling.infrastructure.annotation_state_queries import (
    latest_review_decisions,
)
from apps.backend.src.shared.models import MediaAsset
from sqlalchemy.ext.asyncio import AsyncSession


async def training_media(project_media: list[MediaAsset], project_id: str, db: AsyncSession) -> list[MediaAsset]:
    if not any(ann.is_model_generated for media in project_media for ann in media.annotations):
        return project_media
    latest = await latest_review_decisions(project_id, db)
    eligible = []
    for media in project_media:
        if not any(ann.is_model_generated for ann in media.annotations):
            eligible.append(media)
            continue
        decision = latest.get(media.id)
        if decision and decision.status == "approved" and decision.annotation_revision == annotation_revision(media.annotations):
            eligible.append(media)
    return eligible
