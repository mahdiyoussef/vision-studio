from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from apps.backend.src.shared.models import Annotation, AnnotationReviewDecision, MediaAsset


async def lock_annotation_image(media_id: str, db: AsyncSession) -> MediaAsset | None:
    # The UPDATE acquires SQLite's writer lock before checking the revision.
    await db.execute(
        update(MediaAsset).where(MediaAsset.id == media_id).values(annotation_status=MediaAsset.annotation_status),
    )
    return await db.get(MediaAsset, media_id, populate_existing=True)


async def latest_review_decisions(project_id: str, db: AsyncSession) -> dict[str, AnnotationReviewDecision]:
    stmt = (
        select(AnnotationReviewDecision)
        .where(AnnotationReviewDecision.project_id == project_id)
        .order_by(AnnotationReviewDecision.created_at.desc(), AnnotationReviewDecision.id.desc())
    )
    latest: dict[str, AnnotationReviewDecision] = {}
    for row in await db.scalars(stmt):
        latest.setdefault(row.media_id, row)
    return latest


async def annotation_rows(media_id: str, db: AsyncSession):
    stmt = (
        select(Annotation)
        .where(Annotation.media_id == media_id)
        .order_by(Annotation.created_at, Annotation.id)
        .execution_options(populate_existing=True)
    )
    return (await db.scalars(stmt)).all()
