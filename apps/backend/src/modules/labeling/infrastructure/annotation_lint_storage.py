import hashlib
from collections import defaultdict

from PIL import Image, ImageOps
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.backend.src.shared.models import LintFlagRecord, MediaAsset, MediaGeoReference, Project
from apps.backend.src.modules.labeling.domain.annotation_linter import RULE_VERSION


def find_near_duplicates(media_list: list[MediaAsset]) -> list[dict]:
    candidates = defaultdict(list)
    pairs = []
    for current in media_list:
        try:
            with Image.open(current.file_path) as source:
                image = ImageOps.exif_transpose(source)
                luminance = list(image.convert("L").resize((9, 8)).getdata())
                color = image.convert("RGB").resize((1, 1)).getpixel((0, 0))
        except (OSError, ValueError, Image.DecompressionBombError):
            continue
        signature = sum(
            int(luminance[y * 9 + x] > luminance[y * 9 + x + 1]) << (y * 8 + x)
            for y in range(8) for x in range(8)
        )
        keys = [(chunk, (signature >> (13 * chunk)) & 8191) for chunk in range(5)]
        related = {row[0].id: row for key in keys for row in candidates[key]}
        for other, first_signature, first_color in related.values():
            distance = (signature ^ first_signature).bit_count()
            if distance <= 4 and max(abs(left - right) for left, right in zip(color, first_color, strict=True)) <= 24:
                pairs.append({
                    "first_media_id": other.id, "first_filename": other.filename,
                    "second_media_id": current.id, "second_filename": current.filename, "distance": distance,
                })
                if len(pairs) == 200:
                    return pairs
        for key in keys:
            candidates[key].append((current, signature, color))
    return pairs


async def load_lint_inputs(project_id: str, db: AsyncSession):
    project = await db.get(Project, project_id)
    task_type = project.task_type if project else "detection"
    media_list = (await db.scalars(
        select(MediaAsset).where(MediaAsset.project_id == project_id).order_by(MediaAsset.id),
    )).all()
    geo_refs = set((await db.scalars(
        select(MediaGeoReference.media_id).join(MediaAsset, MediaAsset.id == MediaGeoReference.media_id)
        .where(MediaAsset.project_id == project_id)
    )).all())
    geo_metadata = dict((await db.execute(
        select(MediaGeoReference.media_id, MediaGeoReference.source_metadata)
        .join(MediaAsset, MediaAsset.id == MediaGeoReference.media_id)
        .where(MediaAsset.project_id == project_id)
    )).all())
    return task_type, media_list, geo_refs, geo_metadata


async def prepare_lint_flags(project_id: str, db: AsyncSession) -> set[str]:
    dismissed = set(await db.scalars(
        select(LintFlagRecord.issue_signature).where(
            LintFlagRecord.project_id == project_id, LintFlagRecord.dismissed.is_(True),
            LintFlagRecord.rule_version == RULE_VERSION,
        ),
    ))
    await db.execute(delete(LintFlagRecord).where(
        LintFlagRecord.project_id == project_id, LintFlagRecord.dismissed.is_(False),
    ))
    return dismissed
