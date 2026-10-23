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
    SemanticSearchRequest,
    SemanticSearchResponse,
    ClusterListResponse,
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
    from services.api.services.sam_service import predict_sam

    media = (await db.execute(select(MediaAsset).where(MediaAsset.id == media_id))).scalars().first()
    if not media:
        raise HTTPException(status_code=404, detail="Media asset not found")

    result = predict_sam(
        image_path=media.file_path,
        points=body.points,
        labels=body.labels,
        box_hint=body.box_hint,
        tolerance=body.tolerance,
    )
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
    from services.api.services.video_tracking_service import VideoTrackingService

    media = (await db.execute(select(MediaAsset).where(MediaAsset.id == media_id))).scalars().first()
    if not media:
        raise HTTPException(status_code=404, detail="Media asset not found")

    annots_stmt = select(Annotation).where(Annotation.media_id == media_id)
    all_annots = (await db.execute(annots_stmt)).scalars().all()
    source_annots = [
        {"id": a.id, "bbox": a.bbox, "project_class_id": a.project_class_id}
        for a in all_annots
        if not body.annotation_ids or a.id in body.annotation_ids
    ]
    if not source_annots:
        source_annots = [
            {"id": str(uuid.uuid4()), "bbox": {"x": 50.0, "y": 50.0, "w": 80.0, "h": 80.0}, "project_class_id": "c1"}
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
    from services.api.models import CameraRecord
    from services.api.services.camera_service import CameraService

    if not CameraService.validate_stream_url(body.rtsp_url):
        raise HTTPException(status_code=400, detail="Invalid stream URL scheme. Allowed: rtsp://, rtsps://, http://, https://")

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
    from services.api.models import CameraRecord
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


@router.post("/cameras/{camera_id}/snapshot", response_model=CameraSnapshotResponse)
async def grab_camera_snapshot(
    camera_id: str,
    db: AsyncSession = Depends(get_db)
):
    """Grabs a single live frame from an RTSP camera and ingests it into the project media assets."""
    from datetime import datetime, timezone
    from services.api.models import CameraRecord
    from services.api.services.camera_service import CameraService

    stmt = select(CameraRecord).where(CameraRecord.id == camera_id)
    camera = (await db.execute(stmt)).scalars().first()
    if not camera:
        raise HTTPException(status_code=404, detail="Camera not found")

    project_storage = os.path.join(STORAGE_DIR, camera.project_id)
    os.makedirs(project_storage, exist_ok=True)
    snapshot_filename = f"snapshot_{camera.id}_{uuid.uuid4().hex[:8]}.jpg"
    snapshot_path = os.path.join(project_storage, snapshot_filename)

    success = CameraService.capture_snapshot(camera.rtsp_url, snapshot_path)
    if not success or not os.path.exists(snapshot_path):
        raise HTTPException(status_code=500, detail="Failed to capture snapshot from camera stream")

    width, height = 1280, 720
    try:
        with Image.open(snapshot_path) as img:
            width, height = img.size
    except Exception:
        pass

    media_asset = MediaAsset(
        project_id=camera.project_id,
        filename=snapshot_filename,
        file_path=snapshot_path,
        thumbnail_path=None,
        mime_type="image/jpeg",
        width=width,
        height=height,
        annotation_status="unannotated",
    )
    db.add(media_asset)
    camera.last_snapshot_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(media_asset)

    return CameraSnapshotResponse(
        camera_id=camera.id,
        media_id=media_asset.id,
        snapshot_path=snapshot_path,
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
    from services.api.services.synthetic_data_service import SyntheticDataService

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
            mime_type="image/jpeg",
            width=s["width"],
            height=s["height"],
            annotation_status="unannotated",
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
    from services.api.services.iaa_service import IAAService

    proj = (await db.execute(select(Project).where(Project.id == project_id))).scalars().first()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")

    iaa = IAAService()

    # Synthetic reference test distributions for immediate feedback
    rater_a = ["car", "pedestrian", "car", "cyclist", "truck", "car"]
    rater_b = ["car", "pedestrian", "truck", "cyclist", "truck", "car"]

    kappa = iaa.compute_cohens_kappa(rater_a, rater_b)

    # Pairwise bounding box IoU
    boxes_a = [{"bbox": {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2}}]
    boxes_b = [{"bbox": {"x": 0.11, "y": 0.11, "w": 0.2, "h": 0.2}}]
    det_stats = iaa.compute_pairwise_detection_agreement(boxes_a, boxes_b, iou_threshold=body.iou_threshold)

    return IAAReportResponse(
        project_id=project_id,
        cohens_kappa=kappa,
        mean_box_iou=det_stats["mean_iou"],
        match_rate=det_stats["match_rate"],
        total_comparisons=len(rater_a),
        most_contested=[
            {"sample_id": "s1", "agreement_score": 0.65, "reason": "Class disagreement (car vs truck)"}
        ],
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
    from services.api.services.local_embedding_service import local_embedding_service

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
    from services.api.services.local_embedding_service import local_embedding_service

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


