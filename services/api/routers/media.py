import os
import shutil
import uuid
from typing import List
from PIL import Image
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, status
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload

from services.api.database import get_db
from services.api.models import Project, MediaAsset, Annotation, ProjectClass
from services.api.schemas import (
    MediaAssetResponse,
    AnnotationCreate,
    AnnotationResponse,
    BulkUploadReport,
    ExportRequest,
    ReviewResponse,
    ReviewStatusUpdateRequest,
)
from services.api.services.export_service import export_coco, export_yolo_zip, is_polygon_self_intersecting

router = APIRouter(tags=["Media & Annotations"])

STORAGE_DIR = os.path.abspath("./storage")
THUMBNAIL_DIR = os.path.join(STORAGE_DIR, "thumbnails")
os.makedirs(STORAGE_DIR, exist_ok=True)
os.makedirs(THUMBNAIL_DIR, exist_ok=True)

ALLOWED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp", "image/bmp"}
EXT_TO_MIME = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
}


def generate_thumbnail(img_path: str, thumb_path: str, max_size=(200, 200)):
    try:
        with Image.open(img_path) as img:
            img.thumbnail(max_size)
            img.save(thumb_path)
    except Exception as e:
        print(f"Thumbnail generation error for {img_path}: {e}")


@router.post("/projects/{project_id}/media", response_model=BulkUploadReport)
async def bulk_upload_media(
    project_id: str,
    files: List[UploadFile] = File(...),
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

    for file in files:
        filename = file.filename or f"image_{uuid.uuid4()}.jpg"
        ext = os.path.splitext(filename)[1].lower()
        mime_type = file.content_type
        if mime_type not in ALLOWED_MIME_TYPES and ext in EXT_TO_MIME:
            mime_type = EXT_TO_MIME[ext]

        if mime_type not in ALLOWED_MIME_TYPES:
            skipped_files.append({
                "filename": filename,
                "reason": f"Unsupported MIME type: {file.content_type}"
            })
            continue

        file_id = str(uuid.uuid4())
        filename = file.filename or f"image_{file_id}.jpg"
        save_path = os.path.join(project_storage, f"{file_id}_{filename}")
        thumb_path = os.path.join(project_thumbs, f"{file_id}_{filename}")

        with open(save_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        # Get image dimensions & create thumbnail
        width, height = None, None
        try:
            with Image.open(save_path) as img:
                width, height = img.size
            generate_thumbnail(save_path, thumb_path)
        except Exception:
            pass

        media = MediaAsset(
            id=file_id,
            project_id=project_id,
            filename=filename,
            file_path=save_path,
            thumbnail_path=thumb_path,
            mime_type=file.content_type or "image/jpeg",
            width=width,
            height=height,
            annotation_status="unannotated"
        )
        db.add(media)
        uploaded_assets.append(media)

    await db.commit()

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


@router.get("/media/{media_id}/annotations", response_model=List[AnnotationResponse])
async def get_media_annotations(media_id: str, db: AsyncSession = Depends(get_db)):
    stmt = select(Annotation).where(Annotation.media_id == media_id)
    result = await db.execute(stmt)
    return result.scalars().all()


@router.post("/media/{media_id}/annotations", response_model=List[AnnotationResponse])
async def save_media_annotations(
    media_id: str,
    annotations_in: List[AnnotationCreate],
    db: AsyncSession = Depends(get_db)
):
    stmt = select(MediaAsset).where(MediaAsset.id == media_id).options(selectinload(MediaAsset.annotations))
    result = await db.execute(stmt)
    media = result.scalars().first()
    if not media:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media asset not found")

    # Validate self-intersection for polygon annotations
    for ann in annotations_in:
        if ann.annotation_type == "polygon" and "points" in ann.coordinates:
            pts = ann.coordinates["points"]
            if is_polygon_self_intersecting(pts):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Self-intersecting polygon detected. Please correct the vertices before saving."
                )

    # Replace old annotations with new list
    for old_ann in media.annotations:
        await db.delete(old_ann)

    new_annotations = []
    for ann in annotations_in:
        db_ann = Annotation(
            media_id=media_id,
            project_class_id=ann.project_class_id,
            annotation_type=ann.annotation_type,
            coordinates=ann.coordinates,
            bbox=ann.bbox,
            area=ann.area,
            is_model_generated=ann.is_model_generated
        )
        db.add(db_ann)
        new_annotations.append(db_ann)

    # Update media annotation status
    media.annotation_status = "completed" if len(new_annotations) > 0 else "unannotated"
    await db.commit()

    # Re-fetch annotations
    stmt = select(Annotation).where(Annotation.media_id == media_id)
    result = await db.execute(stmt)
    return result.scalars().all()


@router.post("/projects/{project_id}/export")
async def export_dataset(
    project_id: str,
    req: ExportRequest,
    db: AsyncSession = Depends(get_db)
):
    if req.format == "coco":
        data = await export_coco(project_id, req.train_ratio, db)
        return data
    elif req.format == "yolo":
        zip_path = await export_yolo_zip(project_id, req.train_ratio, db)
        return FileResponse(
            zip_path,
            media_type="application/zip",
            filename=f"project_{project_id}_YOLO.zip"
        )
    else:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported export format")


@router.post("/projects/{project_id}/media/{media_id}/import-annotations")
async def import_media_annotations(
    project_id: str,
    media_id: str,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db)
):
    """Import external annotations (Pascal VOC XML, CVAT XML, LabelMe JSON) into a media asset."""
    from services.api.services.annotation_import_service import import_annotations_to_media

    content_bytes = await file.read()
    raw_text = content_bytes.decode("utf-8", errors="ignore")

    try:
        count, new_classes = await import_annotations_to_media(
            project_id=project_id,
            media_id=media_id,
            raw_content=raw_text,
            db=db,
        )
        return {
            "status": "success",
            "imported_annotations": count,
            "new_classes_created": new_classes,
        }
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))



# --- Collaborative Review Workflow (F19) ---

@router.post("/projects/{project_id}/media/{media_id}/review", response_model=ReviewResponse)
async def submit_or_update_media_review(
    project_id: str,
    media_id: str,
    body: ReviewStatusUpdateRequest,
    db: AsyncSession = Depends(get_db)
):
    """Submits or updates annotation QA review status (approved, changes_requested, pending)."""
    from services.api.models import ReviewRecord

    media_stmt = select(MediaAsset).where(MediaAsset.id == media_id, MediaAsset.project_id == project_id)
    media = (await db.execute(media_stmt)).scalars().first()
    if not media:
        raise HTTPException(status_code=404, detail="Media asset not found")

    rev_stmt = select(ReviewRecord).where(ReviewRecord.media_id == media_id)
    review = (await db.execute(rev_stmt)).scalars().first()

    if not review:
        review = ReviewRecord(
            project_id=project_id,
            media_id=media_id,
            status=body.status,
            notes=body.notes,
        )
        db.add(review)
    else:
        review.status = body.status
        if body.notes is not None:
            review.notes = body.notes

    # Keep media annotation_status aligned
    if body.status == "approved":
        media.annotation_status = "completed"

    await db.commit()
    await db.refresh(review)
    return ReviewResponse.model_validate(review)


@router.get("/projects/{project_id}/media/{media_id}/review", response_model=ReviewResponse)
async def get_media_review(project_id: str, media_id: str, db: AsyncSession = Depends(get_db)):
    """Fetch review history for a media asset."""
    from services.api.models import ReviewRecord

    rev_stmt = select(ReviewRecord).where(ReviewRecord.media_id == media_id, ReviewRecord.project_id == project_id)
    review = (await db.execute(rev_stmt)).scalars().first()
    if not review:
        # Default placeholder review
        review = ReviewRecord(
            project_id=project_id,
            media_id=media_id,
            status="pending",
            notes=None,
        )
        db.add(review)
        await db.commit()
        await db.refresh(review)

    return ReviewResponse.model_validate(review)


@router.get("/projects/{project_id}/review-queue")
async def get_project_review_queue(project_id: str, db: AsyncSession = Depends(get_db)):
    """Fetch all media assets queued for review with their status."""
    from services.api.models import ReviewRecord

    stmt = select(MediaAsset, ReviewRecord).outerjoin(
        ReviewRecord, MediaAsset.id == ReviewRecord.media_id
    ).where(MediaAsset.project_id == project_id)

    res = await db.execute(stmt)
    items = []
    for media, review in res.all():
        items.append({
            "media_id": media.id,
            "filename": media.filename,
            "annotation_status": media.annotation_status,
            "review_status": review.status if review else "pending",
            "review_notes": review.notes if review else None,
            "reviewer_name": review.reviewer_name if review else None,
        })
    return items
