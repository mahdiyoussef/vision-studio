import asyncio
import json
import os
from pathlib import Path
import uuid
from typing import Annotated, List
from xml.etree.ElementTree import ParseError
from PIL import Image
from fastapi import APIRouter, Body, Depends, Header, HTTPException, Response, UploadFile, File, Form, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import delete
from sqlalchemy.orm import selectinload

from apps.backend.src.database.session import get_db
from apps.backend.src.shared.models import (
    Annotation,
    AnnotationAdjudication,
    AnnotationReviewAssignment,
    AnnotationReviewDecision,
    AnnotationReviewSubmission,
    MediaAsset,
    Project,
    ProjectClass,
    ReviewRecord,
)
from apps.backend.src.shared.schemas import (
    MediaAssetResponse,
    CaptureGroupUpdate,
    AnnotationSave,
    AnnotationCreate,
    AnnotationResponse,
    BulkUploadReport,
    ExportRequest,
    ReviewResponse,
    ReviewDecisionResponse,
    ReviewStatusUpdateRequest,
    SamPredictRequest,
    SamPredictResponse,
    VideoPropagateRequest,
    VideoPropagateResponse,
    CameraCreate,
    CameraResponse,
    CameraSnapshotResponse,
    SyntheticBatchCreate,
    SyntheticBatchResponse,
    IAAReportRequest,
    IAAReportResponse,
    ReviewAssignmentCreate,
    ReviewAssignmentResponse,
    ReviewSubmissionCreate,
    ReviewSubmissionResponse,
    ReviewAdjudicationCreate,
    SemanticSearchRequest,
    SemanticSearchResponse,
    ClusterListResponse,
)
from apps.backend.src.modules.labeling.domain.annotation_state import OBJECT_SHAPES
from apps.backend.src.modules.labeling.application.annotation_revision import annotation_revision
from apps.backend.src.modules.labeling.infrastructure.annotation_state_queries import latest_review_decisions, lock_annotation_image
from apps.backend.src.modules.labeling.domain.annotation_validation import check_polygon_budget, validated_annotation
from apps.backend.src.modules.media.application.image_ingestion import (
    MAX_BATCH_BYTES, MAX_FILES, MAX_IMAGE_BYTES, copy_upload, normalize_image,
)
from apps.backend.src.modules.datasets.application.export_service import export_coco, export_yolo_zip

router = APIRouter(tags=["Media & Annotations"])

STORAGE_DIR = os.path.abspath("./storage")
THUMBNAIL_DIR = os.path.join(STORAGE_DIR, "thumbnails")
os.makedirs(STORAGE_DIR, exist_ok=True)
os.makedirs(THUMBNAIL_DIR, exist_ok=True)

def generate_thumbnail(img_path: str, thumb_path: str, max_size=(200, 200)):
    with Image.open(img_path) as img:
        img.thumbnail(max_size)
        img.convert("RGBA").save(thumb_path)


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


async def _annotation_rows(media_id: str, db: AsyncSession):
    stmt = (
        select(Annotation)
        .where(Annotation.media_id == media_id)
        .order_by(Annotation.created_at, Annotation.id)
        .execution_options(populate_existing=True)
    )
    return (await db.scalars(stmt)).all()


@router.get("/media/{media_id}/annotations", response_model=List[AnnotationResponse])
async def get_media_annotations(media_id: str, response: Response, db: AsyncSession = Depends(get_db)):
    rows = await _annotation_rows(media_id, db)
    response.headers["ETag"] = annotation_revision(rows)
    return rows


@router.post("/media/{media_id}/annotations", response_model=List[AnnotationResponse])
async def save_media_annotations(
    media_id: str,
    annotations_in: Annotated[List[AnnotationSave], Body(max_length=3000)],
    response: Response,
    db: AsyncSession = Depends(get_db),
    if_match: str | None = Header(default=None),
):
    try:
        check_polygon_budget(ann.coordinates.get("points") for ann in annotations_in if ann.annotation_type == "polygon")
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    try:
        media = await lock_annotation_image(media_id, db)
        if not media:
            raise HTTPException(status_code=404, detail="Media asset not found")
        previous = {row.id: row for row in media.annotations}
        if if_match is not None and if_match != annotation_revision(previous.values()):
            raise HTTPException(status_code=412, detail="Annotations changed since you opened this image.")

        ids = [ann.id for ann in annotations_in if ann.id is not None]
        if len(set(ids)) != len(ids) or any(annotation_id not in previous for annotation_id in ids):
            raise HTTPException(status_code=400, detail="Annotation IDs must be unique and belong to this image.")
        class_ids = set(await db.scalars(select(ProjectClass.id).where(ProjectClass.project_id == media.project_id)))
        geometries = []
        for index, ann in enumerate(annotations_in):
            if ann.project_class_id not in class_ids:
                raise HTTPException(status_code=400, detail="Annotation classes must belong to this project.")
            try:
                geometries.append(validated_annotation(ann, media.width, media.height))
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=f"Annotation {index + 1}. {exc}") from exc

        for annotation_id in previous.keys() - set(ids):
            await db.delete(previous[annotation_id])
        saved = []
        for ann, geometry in zip(annotations_in, geometries, strict=True):
            fields = {**ann.model_dump(exclude={"id"}), **geometry}
            if ann.id is None:
                row = Annotation(media_id=media_id, **fields)
                db.add(row)
            else:
                row = previous[ann.id]
                for field, value in fields.items():
                    setattr(row, field, value)
            saved.append(row)
        media.annotation_status = "completed" if saved else "unannotated"
        await db.flush()
        # Use the stored representation so a save and the next read return the
        # same revision, including on databases that normalize timestamps.
        stored = {row.id: row for row in await _annotation_rows(media_id, db)}
        result = [AnnotationResponse.model_validate(stored[row.id]) for row in saved]
        response.headers["ETag"] = annotation_revision(stored.values())
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return result


@router.get("/media/{media_id}/annotations/labelme")
async def get_labelme_annotations(media_id: str, db: AsyncSession = Depends(get_db)):
    from apps.backend.src.modules.media.application.annotation_import_service import LABELME_SHAPES

    media = await db.get(MediaAsset, media_id)
    if media is None:
        raise HTTPException(404, "Media asset not found.")
    if not media.width or not media.height:
        raise HTTPException(422, "Image dimensions are unavailable.")
    labels = dict((await db.execute(select(ProjectClass.id, ProjectClass.name).where(
        ProjectClass.project_id == media.project_id,
    ))).all())
    shape_names = {stored: external for external, stored in LABELME_SHAPES.items()}
    shapes = []
    for row in await _annotation_rows(media_id, db):
        if row.annotation_type == "box":
            x, y, width, height = (row.bbox[key] for key in ("x", "y", "w", "h"))
            points = [[x, y], [x + width, y + height]]
        else:
            points = [[point["x"], point["y"]] if isinstance(point, dict) else point
                      for point in row.coordinates["points"]]
        shapes.append({
            "label": labels[row.project_class_id], "shape_type": shape_names[row.annotation_type],
            "points": points, "flags": {}, "group_id": None,
        })
    return {
        "version": "5.0.0", "flags": {}, "shapes": shapes, "imageData": None,
        "imagePath": media.filename.replace("\\", "/").rsplit("/", 1)[-1],
        "imageWidth": media.width, "imageHeight": media.height,
    }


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


@router.post("/projects/{project_id}/media/{media_id}/import-annotations/preview")
async def preview_media_annotations(
    project_id: str,
    media_id: str,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    from apps.backend.src.modules.media.application.annotation_import_service import preview_external_annotations

    limit = 16 * 1024**2
    content_bytes = await file.read(limit + 1)
    if len(content_bytes) > limit:
        raise HTTPException(413, "Choose an annotation file no larger than 16 MiB.")
    try:
        raw_text = content_bytes.decode("utf-8-sig")
        report = await preview_external_annotations(project_id, media_id, raw_text, db)
        report["revision"] = annotation_revision(await _annotation_rows(media_id, db))
        return report
    except HTTPException:
        await db.rollback()
        raise
    except (UnicodeError, ParseError, KeyError, AttributeError, ValueError, TypeError, ArithmeticError, RecursionError) as exc:
        await db.rollback()
        raise HTTPException(422, "The file contains invalid or unsupported annotations. Check its format, labels, and geometry.") from exc


@router.post("/projects/{project_id}/media/{media_id}/import-annotations")
async def import_media_annotations(
    project_id: str,
    media_id: str,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    mapping: str = Form("{}"),
    revision: str | None = Form(None),
):
    """Import external annotations (Pascal VOC XML, CVAT XML, LabelMe JSON) into a media asset."""
    from apps.backend.src.modules.media.application.annotation_import_service import import_annotations_to_media

    limit = 16 * 1024**2
    content_bytes = await file.read(limit + 1)
    if len(content_bytes) > limit:
        raise HTTPException(413, "Choose an annotation file no larger than 16 MiB.")

    try:
        raw_text = content_bytes.decode("utf-8-sig")
        destinations = json.loads(mapping)
        if not isinstance(destinations, dict) or any(
            value is not None and not isinstance(value, str)
            for value in destinations.values()
        ):
            raise ValueError("Map each external label to a project label or skip it.")
        if revision is not None:
            current_revision = annotation_revision(await _annotation_rows(media_id, db))
            if revision != current_revision:
                raise HTTPException(409, "Annotations changed after the import preview. Preview the file again.")
        count, new_classes = await import_annotations_to_media(
            project_id=project_id,
            media_id=media_id,
            raw_content=raw_text,
            db=db,
            mapping=destinations if mapping != "{}" else None,
        )
        return {
            "status": "success",
            "imported_annotations": count,
            "new_classes_created": new_classes,
        }
    except HTTPException:
        await db.rollback()
        raise
    except (UnicodeError, ParseError, KeyError, AttributeError, ValueError, TypeError, ArithmeticError, RecursionError) as exc:
        await db.rollback()
        raise HTTPException(422, "The file contains invalid or unsupported annotations. Check its format, labels, and geometry.") from exc



# --- Collaborative Review Workflow (F19) ---

def _review_response(media: MediaAsset, review: ReviewRecord | None, decision: AnnotationReviewDecision | None):
    if review is None:
        return ReviewResponse(
            id=f"pending:{media.id}", project_id=media.project_id, media_id=media.id,
            status="pending", reviewer_name="Lead Reviewer", created_at=media.created_at, updated_at=media.created_at,
        )
    current = decision is not None and decision.annotation_revision == annotation_revision(media.annotations)
    result = ReviewResponse.model_validate(review)
    result.needs_review = result.status != "approved" or not current
    if result.status == "approved" and not current:
        result.status = "pending"
    return result


@router.post("/projects/{project_id}/media/{media_id}/review", response_model=ReviewResponse)
async def submit_or_update_media_review(
    project_id: str,
    media_id: str,
    body: ReviewStatusUpdateRequest,
    db: AsyncSession = Depends(get_db),
    if_match: str | None = Header(default=None),
):
    try:
        media = await lock_annotation_image(media_id, db)
        if not media or media.project_id != project_id:
            raise HTTPException(status_code=404, detail="Media asset not found")
        revision = annotation_revision(media.annotations)
        if if_match is not None and if_match != revision:
            raise HTTPException(status_code=412, detail="The annotations changed. Reload the image before recording a review.")
        if body.status == "changes_requested" and not (body.notes or "").strip():
            raise HTTPException(status_code=400, detail="Add a note before requesting changes.")
        reviewer = body.reviewer_name.strip()
        if not reviewer:
            raise HTTPException(status_code=400, detail="Enter the reviewer name.")

        stmt = select(ReviewRecord).where(ReviewRecord.media_id == media_id, ReviewRecord.project_id == project_id)
        review = (await db.scalars(stmt)).first()
        if review is None:
            review = ReviewRecord(project_id=project_id, media_id=media_id)
            db.add(review)
        review.status = body.status
        review.notes = (body.notes or "").strip() or None
        review.reviewer_name = reviewer
        decision = AnnotationReviewDecision(
            project_id=project_id, media_id=media_id, status=review.status, notes=review.notes,
            reviewer_name=reviewer, annotation_revision=revision,
        )
        db.add(decision)
        await db.flush()
        result = _review_response(media, review, decision)
        await db.commit()
        return result
    except Exception:
        await db.rollback()
        raise


@router.get("/projects/{project_id}/media/{media_id}/review", response_model=ReviewResponse)
async def get_media_review(project_id: str, media_id: str, db: AsyncSession = Depends(get_db)):
    media = await db.get(MediaAsset, media_id)
    if not media or media.project_id != project_id:
        raise HTTPException(status_code=404, detail="Media asset not found")
    stmt = select(ReviewRecord).where(ReviewRecord.media_id == media_id, ReviewRecord.project_id == project_id)
    review = (await db.scalars(stmt)).first()
    decision = await db.scalar(
        select(AnnotationReviewDecision)
        .where(AnnotationReviewDecision.media_id == media_id, AnnotationReviewDecision.project_id == project_id)
        .order_by(AnnotationReviewDecision.created_at.desc(), AnnotationReviewDecision.id.desc()).limit(1)
    )
    return _review_response(media, review, decision)


@router.get("/projects/{project_id}/media/{media_id}/review/history", response_model=List[ReviewDecisionResponse])
async def get_media_review_history(project_id: str, media_id: str, db: AsyncSession = Depends(get_db)):
    media = await db.get(MediaAsset, media_id)
    if not media or media.project_id != project_id:
        raise HTTPException(status_code=404, detail="Media asset not found")
    return (await db.scalars(
        select(AnnotationReviewDecision)
        .where(AnnotationReviewDecision.project_id == project_id, AnnotationReviewDecision.media_id == media_id)
        .order_by(AnnotationReviewDecision.created_at.desc(), AnnotationReviewDecision.id.desc())
    )).all()


@router.get("/projects/{project_id}/review-queue")
async def get_project_review_queue(project_id: str, db: AsyncSession = Depends(get_db)):
    stmt = (
        select(MediaAsset, ReviewRecord)
        .outerjoin(ReviewRecord, (MediaAsset.id == ReviewRecord.media_id) & (ReviewRecord.project_id == project_id))
        .where(MediaAsset.project_id == project_id)
        .order_by(MediaAsset.created_at)
    )
    latest = await latest_review_decisions(project_id, db)
    items = []
    for media, record in (await db.execute(stmt)).all():
        review = _review_response(media, record, latest.get(media.id))
        items.append({
            "media_id": media.id,
            "filename": media.filename,
            "annotation_status": media.annotation_status,
            "review_status": review.status,
            "review_notes": review.notes,
            "reviewer_name": review.reviewer_name,
        })
    return items


@router.post("/projects/{project_id}/review-assignments", response_model=ReviewAssignmentResponse)
async def create_review_assignment(project_id: str, body: ReviewAssignmentCreate, db: AsyncSession = Depends(get_db)):
    media = await lock_annotation_image(body.media_id, db)
    if media is None or media.project_id != project_id:
        raise HTTPException(404, "Media asset not found in this project.")
    reviewer = body.reviewer_name.strip()
    existing = await db.scalar(
        select(AnnotationReviewAssignment).where(
            AnnotationReviewAssignment.project_id == project_id,
            AnnotationReviewAssignment.media_id == body.media_id,
            AnnotationReviewAssignment.reviewer_name == reviewer,
        )
    )
    if existing is not None:
        raise HTTPException(409, "This reviewer already has an assignment for the image.")
    assignment = AnnotationReviewAssignment(
        project_id=project_id,
        media_id=body.media_id,
        reviewer_name=reviewer,
        base_revision=annotation_revision(media.annotations),
    )
    db.add(assignment)
    await db.commit()
    await db.refresh(assignment)
    return assignment


@router.post(
    "/projects/{project_id}/review-assignments/{assignment_id}/submissions",
    response_model=ReviewSubmissionResponse,
)
async def submit_review_assignment(
    project_id: str,
    assignment_id: str,
    body: ReviewSubmissionCreate,
    db: AsyncSession = Depends(get_db),
):
    assignment = await db.get(AnnotationReviewAssignment, assignment_id)
    if assignment is None or assignment.project_id != project_id:
        raise HTTPException(404, "Review assignment not found.")
    if assignment.status == "submitted":
        raise HTTPException(409, "This independent assignment already has a submission.")
    if body.annotation_revision != assignment.base_revision:
        raise HTTPException(409, "Submit against the assignment revision only.")
    submission = AnnotationReviewSubmission(
        assignment_id=assignment.id,
        project_id=project_id,
        media_id=assignment.media_id,
        reviewer_name=assignment.reviewer_name,
        annotation_revision=body.annotation_revision,
        annotations=body.annotations,
    )
    assignment.status = "submitted"
    db.add(submission)
    await db.commit()
    await db.refresh(submission)
    return submission


@router.get("/projects/{project_id}/review-submissions")
async def list_review_submissions(project_id: str, db: AsyncSession = Depends(get_db)):
    if await db.scalar(select(Project.id).where(Project.id == project_id)) is None:
        raise HTTPException(404, "Project not found.")
    submissions = (await db.scalars(
        select(AnnotationReviewSubmission)
        .where(AnnotationReviewSubmission.project_id == project_id)
        .order_by(AnnotationReviewSubmission.created_at.desc(), AnnotationReviewSubmission.id.desc())
    )).all()
    return [
        ReviewSubmissionResponse.model_validate(submission).model_dump()
        for submission in submissions
    ]


@router.post("/projects/{project_id}/media/{media_id}/adjudicate")
async def adjudicate_review(
    project_id: str,
    media_id: str,
    body: ReviewAdjudicationCreate,
    db: AsyncSession = Depends(get_db),
):
    media = await lock_annotation_image(media_id, db)
    if media is None or media.project_id != project_id:
        raise HTTPException(404, "Media asset not found.")
    submission = await db.get(AnnotationReviewSubmission, body.chosen_submission_id)
    if submission is None or submission.project_id != project_id or submission.media_id != media_id:
        raise HTTPException(404, "Chosen review submission not found for this image.")
    if submission.annotation_revision != body.annotation_revision:
        raise HTTPException(409, "The adjudication revision does not match the chosen submission.")

    classes = set((await db.scalars(
        select(ProjectClass.id).where(ProjectClass.project_id == project_id)
    )).all())
    await db.execute(delete(Annotation).where(Annotation.media_id == media_id))
    for item in submission.annotations:
        class_id = item.get("project_class_id")
        annotation_type = item.get("annotation_type", "box")
        coordinates = item.get("coordinates")
        bbox = item.get("bbox")
        if class_id not in classes or not isinstance(coordinates, dict) or not isinstance(bbox, dict):
            raise HTTPException(422, "The chosen submission contains invalid geometry or labels.")
        incoming = AnnotationCreate(
            project_class_id=class_id,
            annotation_type=annotation_type,
            coordinates=coordinates,
            bbox=bbox,
            area=item.get("area"),
        )
        geometry = validated_annotation(incoming, media.width, media.height)
        db.add(Annotation(media_id=media_id, project_class_id=class_id, annotation_type=annotation_type,
                         coordinates=geometry["coordinates"], bbox=geometry["bbox"], area=geometry["area"]))
    await db.flush()
    adjudication = AnnotationAdjudication(
        project_id=project_id,
        media_id=media_id,
        reviewer_name=body.reviewer_name,
        chosen_submission_id=submission.id,
        annotation_revision=annotation_revision(await _annotation_rows(media_id, db)),
        notes=body.notes,
    )
    db.add(adjudication)
    await db.commit()
    await db.refresh(adjudication)
    return {
        "id": adjudication.id,
        "project_id": adjudication.project_id,
        "media_id": adjudication.media_id,
        "reviewer_name": adjudication.reviewer_name,
        "chosen_submission_id": adjudication.chosen_submission_id,
        "annotation_revision": adjudication.annotation_revision,
        "notes": adjudication.notes,
        "created_at": adjudication.created_at,
    }


# --- F1: SAM 2 Auto-Segmentation ---

@router.post("/media/{media_id}/sam/predict", response_model=SamPredictResponse)
async def predict_sam_mask(
    media_id: str,
    body: SamPredictRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Computes an interactive segmentation mask from positive/negative prompt points
    and/or bounding box hints, simplifying to clean polygon contours.
    """
    from apps.backend.src.modules.labeling.application.sam_service import predict_sam

    media = (await db.execute(select(MediaAsset).where(MediaAsset.id == media_id))).scalars().first()
    if not media:
        raise HTTPException(status_code=404, detail="Media asset not found")

    try:
        result = predict_sam(
            image_path=media.file_path,
            points=body.points,
            labels=body.labels,
            box_hint=body.box_hint,
            tolerance=body.tolerance,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return SamPredictResponse(**result)


# --- F2: Smart Label Propagation (Video) ---

@router.post("/media/video/{media_id}/propagate", response_model=VideoPropagateResponse)
async def propagate_video_annotations(
    media_id: str,
    body: VideoPropagateRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Propagates keyframe annotations across sequential frames using local object tracking (CSRT/ByteTrack).
    """
    from apps.backend.src.modules.labeling.application.video_tracking_service import VideoTrackingService

    media = (await db.execute(select(MediaAsset).where(MediaAsset.id == media_id))).scalars().first()
    if not media:
        raise HTTPException(status_code=404, detail="Media asset not found")

    annots_stmt = select(Annotation).where(Annotation.media_id == media_id)
    all_annots = (await db.execute(annots_stmt)).scalars().all()
    source_annots = [
        {"id": a.id, "bbox": a.bbox, "project_class_id": a.project_class_id}
        for a in all_annots
        if a.annotation_type in OBJECT_SHAPES and (not body.annotation_ids or a.id in body.annotation_ids)
    ]
    tracker = VideoTrackingService(tracker_type=body.tracker)
    propagated = tracker.propagate_boxes(
        start_frame=body.start_frame,
        end_frame=body.end_frame,
        source_annotations=source_annots,
    )

    return VideoPropagateResponse(
        task_id=str(uuid.uuid4()),
        propagated_count=len(propagated),
        annotations=propagated,
    )


# --- F14: RTSP / IP Camera Connector ---

@router.post("/projects/{project_id}/cameras", response_model=CameraResponse, status_code=status.HTTP_201_CREATED)
async def create_camera(
    project_id: str,
    body: CameraCreate,
    db: AsyncSession = Depends(get_db)
):
    """Registers an RTSP or HTTP camera stream for a project."""
    from apps.backend.src.shared.models import CameraRecord
    from apps.backend.src.modules.inference.infrastructure.camera_service import CameraService

    if not CameraService.validate_stream_url(body.rtsp_url):
        raise HTTPException(status_code=400, detail="Enter a stream URL with a host and an RTSP, RTSPS, HTTP, or HTTPS scheme.")

    p_stmt = select(Project).where(Project.id == project_id)
    if not (await db.execute(p_stmt)).scalars().first():
        raise HTTPException(status_code=404, detail="Project not found")

    pwd_hash = CameraService.encrypt_credential(body.password) if body.password else None
    camera = CameraRecord(
        project_id=project_id,
        name=body.name,
        rtsp_url=body.rtsp_url,
        username_enc=body.username,
        password_enc=pwd_hash,
    )
    db.add(camera)
    await db.commit()
    await db.refresh(camera)

    return CameraResponse(
        id=camera.id,
        project_id=camera.project_id,
        name=camera.name,
        rtsp_url=camera.rtsp_url,
        has_credentials=bool(camera.password_enc or camera.username_enc),
        last_snapshot_at=camera.last_snapshot_at,
        created_at=camera.created_at,
    )


@router.get("/projects/{project_id}/cameras", response_model=List[CameraResponse])
async def list_cameras(project_id: str, db: AsyncSession = Depends(get_db)):
    """Lists all IP/RTSP cameras configured for a project."""
    from apps.backend.src.shared.models import CameraRecord
    stmt = select(CameraRecord).where(CameraRecord.project_id == project_id)
    cameras = (await db.execute(stmt)).scalars().all()
    return [
        CameraResponse(
            id=c.id,
            project_id=c.project_id,
            name=c.name,
            rtsp_url=c.rtsp_url,
            has_credentials=bool(c.password_enc or c.username_enc),
            last_snapshot_at=c.last_snapshot_at,
            created_at=c.created_at,
        )
        for c in cameras
    ]


@router.get("/projects/{project_id}/cameras/diagnostics")
async def get_camera_fleet_diagnostics(project_id: str, db: AsyncSession = Depends(get_db)):
    """Return credential-safe diagnostics for all configured cameras in a project."""
    from apps.backend.src.shared.models import CameraRecord
    from apps.backend.src.modules.inference.infrastructure.camera_service import CameraService

    if await db.get(Project, project_id) is None:
        raise HTTPException(404, "Project not found")
    cameras = (await db.execute(select(CameraRecord).where(CameraRecord.project_id == project_id))).scalars().all()
    items = [
        CameraService.diagnose_camera(c.id, c.name, c.rtsp_url, c.last_snapshot_at)
        for c in cameras
    ]
    return {
        "project_id": project_id,
        "total_cameras": len(items),
        "ready_count": sum(1 for item in items if item["status"] == "ready"),
        "cameras": items,
    }


@router.post("/cameras/{camera_id}/snapshot", response_model=CameraSnapshotResponse)
async def grab_camera_snapshot(
    camera_id: str,
    db: AsyncSession = Depends(get_db)
):
    """Grabs a single live frame from an RTSP camera and ingests it into the project media assets."""
    from datetime import datetime, timezone
    from apps.backend.src.shared.models import CameraRecord
    from apps.backend.src.modules.inference.infrastructure.camera_service import CameraService
    from apps.backend.src.modules.inference.application.inference_sources import SourceUnavailable

    stmt = select(CameraRecord).where(CameraRecord.id == camera_id)
    camera = (await db.execute(stmt)).scalars().first()
    if not camera:
        raise HTTPException(status_code=404, detail="Camera not found")
    if not CameraService.validate_stream_url(camera.rtsp_url):
        raise HTTPException(422, "The saved camera stream URL is invalid.")

    project_storage = os.path.join(STORAGE_DIR, camera.project_id)
    os.makedirs(project_storage, exist_ok=True)
    snapshot_filename = f"snapshot_{camera.id}_{uuid.uuid4().hex[:8]}.jpg"
    snapshot_path = Path(project_storage) / snapshot_filename
    try:
        try:
            await asyncio.to_thread(CameraService.capture_snapshot, camera.rtsp_url, snapshot_path)
        except SourceUnavailable as error:
            raise HTTPException(503, "Could not capture a frame. Check that the camera is online and the stream URL is correct.") from error
        try:
            width, height, _, _, _ = await asyncio.to_thread(normalize_image, snapshot_path)
        except (OSError, ValueError, Image.DecompressionBombError) as error:
            raise HTTPException(502, "The camera returned an unreadable snapshot.") from error

        media_asset = MediaAsset(
            project_id=camera.project_id,
            filename=snapshot_filename,
            file_path=str(snapshot_path),
            thumbnail_path=None,
            mime_type="image/jpeg",
            width=width,
            height=height,
            annotation_status="unannotated",
        )
        db.add(media_asset)
        camera.last_snapshot_at = datetime.now(timezone.utc)
        await db.commit()
    except Exception:
        await db.rollback()
        snapshot_path.unlink(missing_ok=True)
        raise
    await db.refresh(media_asset)

    return CameraSnapshotResponse(
        camera_id=camera.id,
        media_id=media_asset.id,
        snapshot_path=str(snapshot_path),
        width=width,
        height=height,
    )


# --- F11: Synthetic Data Generator ---

@router.post("/projects/{project_id}/synthetic-batches", response_model=SyntheticBatchResponse, status_code=status.HTTP_201_CREATED)
async def generate_synthetic_batch(
    project_id: str,
    body: SyntheticBatchCreate,
    db: AsyncSession = Depends(get_db)
):
    """
    Generates synthetic training images via Poisson blending and object compositing,
    automatically generating valid ground-truth bounding box annotations.
    """
    from apps.backend.src.modules.datasets.application.synthetic_data_service import SyntheticDataService

    proj = (await db.execute(select(Project).where(Project.id == project_id))).scalars().first()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")

    out_dir = os.path.join(STORAGE_DIR, project_id, "synthetic")
    svc = SyntheticDataService()
    samples = svc.generate_synthetic_batch(output_dir=out_dir, count=body.count)

    # Ingest synthetic samples to project media assets
    batch_id = str(uuid.uuid4())
    for s in samples:
        asset = MediaAsset(
            project_id=project_id,
            filename=s["filename"],
            file_path=s["file_path"],
            thumbnail_path=None,
            mime_type="image/png" if s["filename"].endswith(".png") else "image/jpeg",
            width=s["width"],
            height=s["height"],
            annotation_status="unannotated",
            source_lineage=s.get("provenance"),
        )
        db.add(asset)

    await db.commit()

    return SyntheticBatchResponse(
        batch_id=batch_id,
        count=len(samples),
        samples=samples,
    )


# --- F12: Inter-Annotator Agreement (IAA) Scoring ---

@router.post("/projects/{project_id}/iaa-report", response_model=IAAReportResponse)
async def compute_iaa_report(
    project_id: str,
    body: IAAReportRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Computes Cohen's Kappa classification agreement and pairwise detection IoU agreement
    across annotators on the project dataset.
    """
    from apps.backend.src.modules.labeling.application.iaa_service import IAAService

    proj = (await db.execute(select(Project).where(Project.id == project_id))).scalars().first()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")

    iaa = IAAService()
    submissions = (await db.scalars(
        select(AnnotationReviewSubmission)
        .where(
            AnnotationReviewSubmission.project_id == project_id,
            AnnotationReviewSubmission.reviewer_name.in_([body.annotator_a, body.annotator_b]),
        )
        .order_by(AnnotationReviewSubmission.media_id, AnnotationReviewSubmission.created_at)
    )).all()
    by_media_reviewer = {}
    for submission in submissions:
        by_media_reviewer.setdefault(submission.media_id, {})[submission.reviewer_name] = submission

    rater_a = []
    rater_b = []
    det_stats = {"mean_iou": 0.0, "match_rate": 0.0, "matched_pairs": 0}
    contested = []
    compared = 0
    for media_id, reviewers in by_media_reviewer.items():
        if body.annotator_a not in reviewers or body.annotator_b not in reviewers:
            continue
        compared += 1
        first = reviewers[body.annotator_a].annotations
        second = reviewers[body.annotator_b].annotations
        classes_a = [row.get("project_class_id") or "" for row in first]
        classes_b = [row.get("project_class_id") or "" for row in second]
        rater_a.extend(classes_a or [""])
        rater_b.extend(classes_b or [""])
        current = iaa.compute_pairwise_detection_agreement(
            [{"bbox": row["bbox"]} for row in first if isinstance(row.get("bbox"), dict)],
            [{"bbox": row["bbox"]} for row in second if isinstance(row.get("bbox"), dict)],
            iou_threshold=body.iou_threshold,
        )
        det_stats["matched_pairs"] += current["matched_pairs"]
        det_stats["mean_iou"] = (
            det_stats["mean_iou"] * (compared - 1) + current["mean_iou"]
        ) / compared
        det_stats["match_rate"] = (
            det_stats["match_rate"] * (compared - 1) + current["match_rate"]
        ) / compared
        if current["match_rate"] < 0.75:
            contested.append({
                "sample_id": media_id,
                "agreement_score": current["match_rate"],
                "reason": f"{current['unmatched_a']} vs {current['unmatched_b']} unmatched annotations",
            })

    kappa = iaa.compute_cohens_kappa(rater_a, rater_b)
    det_stats["mean_iou"] = round(det_stats["mean_iou"], 4)
    det_stats["match_rate"] = round(det_stats["match_rate"], 4)

    return IAAReportResponse(
        project_id=project_id,
        cohens_kappa=kappa,
        mean_box_iou=det_stats["mean_iou"],
        match_rate=det_stats["match_rate"],
        total_comparisons=compared,
        most_contested=sorted(contested, key=lambda row: row["agreement_score"])[:20],
    )


# --- F20: Local Semantic Image Search & Auto-Clustering ---

@router.post("/projects/{project_id}/search", response_model=SemanticSearchResponse)
async def search_semantic_images(
    project_id: str,
    body: SemanticSearchRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Performs 100% offline semantic image search using local normalized feature embeddings.
    """
    from apps.backend.src.modules.inference.infrastructure.local_embedding_service import local_embedding_service

    media_items = (await db.execute(select(MediaAsset).where(MediaAsset.project_id == project_id))).scalars().all()

    query_vec = local_embedding_service.embed_text(body.query)

    corpus = []
    for m in media_items:
        # In a full run vectors are stored in column; here we generate on the fly
        vec = local_embedding_service.embed_image(m.file_path)
        corpus.append({
            "id": m.id,
            "filename": m.filename,
            "vector": vec,
        })

    ranked = local_embedding_service.rank_similar_images(query_vec, corpus, top_k=body.top_k)
    # Remove vector numpy array before returning JSON
    for r in ranked:
        r.pop("vector", None)

    return SemanticSearchResponse(
        query=body.query,
        total_results=len(ranked),
        results=ranked,
    )


@router.get("/projects/{project_id}/clusters", response_model=ClusterListResponse)
async def list_image_clusters(
    project_id: str,
    num_clusters: int = 3,
    db: AsyncSession = Depends(get_db)
):
    """
    Performs local clustering of project image embeddings to spot visual distribution gaps.
    """
    from apps.backend.src.modules.inference.infrastructure.local_embedding_service import local_embedding_service

    media_items = (await db.execute(select(MediaAsset).where(MediaAsset.project_id == project_id))).scalars().all()

    items = []
    for m in media_items:
        vec = local_embedding_service.embed_image(m.file_path)
        items.append({"id": m.id, "vector": vec})

    clusters = local_embedding_service.cluster_embeddings(items, num_clusters=num_clusters)
    return ClusterListResponse(
        project_id=project_id,
        clusters=clusters,
    )
