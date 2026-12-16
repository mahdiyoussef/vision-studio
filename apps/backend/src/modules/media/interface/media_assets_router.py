import asyncio
import os
import uuid
from pathlib import Path
from typing import Annotated, List

from apps.backend.src.database.session import get_db
from apps.backend.src.modules.labeling.infrastructure.annotation_state_queries import (
    lock_annotation_image,
)
from apps.backend.src.modules.media.application.image_ingestion import (
    MAX_BATCH_BYTES,
    MAX_FILES,
    MAX_IMAGE_BYTES,
    copy_upload,
    normalize_image,
)
from apps.backend.src.modules.media.infrastructure.media_storage import (
    STORAGE_DIR,
    THUMBNAIL_DIR,
    generate_thumbnail,
)
from apps.backend.src.shared.models import (
    MediaAsset,
    Project,
)
from apps.backend.src.shared.schemas import (
    BulkUploadReport,
    CaptureGroupUpdate,
    MediaAssetResponse,
)
from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload

router = APIRouter(tags=["Media & Annotations"])


@router.post("/projects/{project_id}/media", response_model=BulkUploadReport)
async def bulk_upload_media(
    project_id: str,
    files: Annotated[List[UploadFile], File(min_length=1, max_length=MAX_FILES)],
    db: AsyncSession = Depends(get_db)
):
    stmt = select(Project).where(Project.id == project_id)
    result = await db.execute(stmt)
    project = result.scalars().first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    project_storage = os.path.join(STORAGE_DIR, project_id)
    project_thumbs = os.path.join(THUMBNAIL_DIR, project_id)
    os.makedirs(project_storage, exist_ok=True)
    os.makedirs(project_thumbs, exist_ok=True)

    uploaded_assets = []
    skipped_files = []

    written = 0
    paths = []
    try:
        for file in files:
            filename = (file.filename or f"image_{uuid.uuid4()}.jpg").replace("\\", "/").rsplit("/", 1)[-1]
            remaining = min(MAX_IMAGE_BYTES, MAX_BATCH_BYTES - written)
            if not filename or len(filename.encode("utf-8")) > 210 or any(ord(char) < 32 for char in filename):
                skipped_files.append({"filename": filename[:210], "reason": "Use a valid image filename."})
                continue
            if file.size is not None and file.size > remaining:
                skipped_files.append({"filename": filename, "reason": "The image exceeds the upload size limit."})
                continue

            file_id = str(uuid.uuid4())
            save_path = Path(project_storage) / f"{file_id}.upload"
            thumb_path = Path(project_thumbs) / f"{file_id}.png"
            paths.extend((save_path, thumb_path))
            try:
                written += await asyncio.to_thread(copy_upload, file.file, save_path, remaining)
            except ValueError as error:
                save_path.unlink(missing_ok=True)
                skipped_files.append({"filename": filename, "reason": str(error)})
                continue
            try:
                width, height, suffix, mime_type, _ = await asyncio.to_thread(normalize_image, save_path)
            except (OSError, ValueError, OverflowError, Image.DecompressionBombError):
                save_path.unlink(missing_ok=True)
                skipped_files.append({"filename": filename, "reason": "Could not decode a supported image."})
                continue

            published = save_path.with_suffix(suffix)
            paths.append(published)
            save_path.replace(published)
            await asyncio.to_thread(generate_thumbnail, str(published), str(thumb_path))
            media = MediaAsset(
                id=file_id, project_id=project_id, filename=filename, file_path=str(published),
                thumbnail_path=str(thumb_path), mime_type=mime_type, width=width,
                height=height, annotation_status="unannotated",
            )
            db.add(media)
            uploaded_assets.append(media)
        await db.commit()
    except Exception:
        await db.rollback()
        for path in paths:
            path.unlink(missing_ok=True)
        raise

    # Refresh items
    media_responses = []
    for media in uploaded_assets:
        await db.refresh(media)
        media_responses.append(MediaAssetResponse(
            id=media.id,
            project_id=media.project_id,
            filename=media.filename,
            file_path=media.file_path,
            thumbnail_path=media.thumbnail_path,
            mime_type=media.mime_type,
            width=media.width,
            height=media.height,
            annotation_status=media.annotation_status,
            annotations_count=len(media.annotations),
            created_at=media.created_at
        ))

    return BulkUploadReport(
        uploaded_count=len(uploaded_assets),
        skipped_count=len(skipped_files),
        skipped_files=skipped_files,
        media_assets=media_responses
    )


@router.get("/projects/{project_id}/media", response_model=List[MediaAssetResponse])
async def list_project_media(project_id: str, db: AsyncSession = Depends(get_db)):
    stmt = (
        select(MediaAsset)
        .where(MediaAsset.project_id == project_id)
        .options(selectinload(MediaAsset.annotations))
        .order_by(MediaAsset.created_at.desc())
    )
    result = await db.execute(stmt)
    media_list = result.scalars().all()

    return [
        MediaAssetResponse(
            id=m.id,
            project_id=m.project_id,
            filename=m.filename,
            file_path=m.file_path,
            thumbnail_path=m.thumbnail_path,
            mime_type=m.mime_type,
            width=m.width,
            height=m.height,
            capture_group=m.capture_group,
            source_lineage=m.source_lineage,
            annotation_status=m.annotation_status,
            annotations_count=len(m.annotations),
            created_at=m.created_at
        )
        for m in media_list
    ]


@router.get("/media/{media_id}/file")
async def get_media_file(media_id: str, db: AsyncSession = Depends(get_db)):
    """Serve the original media file for a given media asset."""
    stmt = select(MediaAsset).where(MediaAsset.id == media_id)
    result = await db.execute(stmt)
    media = result.scalars().first()
    if not media:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media asset not found")

    if not os.path.exists(media.file_path):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media file not found on disk")

    return FileResponse(media.file_path, media_type=media.mime_type)


@router.get("/media/{media_id}/thumbnail")
async def get_media_thumbnail(media_id: str, db: AsyncSession = Depends(get_db)):
    """Serve the thumbnail for a given media asset."""
    stmt = select(MediaAsset).where(MediaAsset.id == media_id)
    result = await db.execute(stmt)
    media = result.scalars().first()
    if not media:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media asset not found")

    if not media.thumbnail_path or not os.path.exists(media.thumbnail_path):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thumbnail not found on disk")

    return FileResponse(media.thumbnail_path, media_type=media.mime_type)


@router.patch("/media/{media_id}/capture-group", response_model=MediaAssetResponse)
async def update_capture_group(media_id: str, body: CaptureGroupUpdate, db: AsyncSession = Depends(get_db)):
    media = await lock_annotation_image(media_id, db)
    if media is None:
        raise HTTPException(404, "Image not found.")
    media.capture_group = (body.capture_group or "").strip() or None
    await db.commit()
    response = MediaAssetResponse.model_validate(media)
    response.annotations_count = len(media.annotations)
    return response
