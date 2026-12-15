import hashlib
import json
from collections.abc import Iterable

from apps.backend.src.shared.models import Annotation, AnnotationReviewDecision, MediaAsset
from apps.backend.src.shared.schemas import AnnotationResponse
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

OBJECT_SHAPES = frozenset({"box", "polygon", "circle"})


def annotation_revision(rows: Iterable[Annotation]) -> str:
    payload = [
        AnnotationResponse.model_validate(row).model_dump(mode="json")
        for row in sorted(rows, key=lambda row: row.id)
    ]
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return f'"{digest}"'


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
