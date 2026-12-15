import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import NAMESPACE_URL, uuid5
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Header, UploadFile, File, Query
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload

from apps.backend.src.database.session import get_db
from apps.backend.src.shared.models import (
    ApiKey, InferenceLog, MediaAsset, ModelVersion, Project, TrainingRun, Annotation,
)
from apps.backend.src.shared.schemas import (
    ApiKeyCreate, ApiKeyResponse, InferenceDetection, InferenceImageResponse,
    InferenceUsageResponse, InferenceLabelRequest, AnnotationResponse,
)
from apps.backend.src.modules.inference.application.inference_service import (
    run_image_inference, run_sliced_inference, hash_key, generate_api_key, sign_predictions, verify_predictions,
)
from apps.backend.src.modules.training.infrastructure.ml_execution import MLUnavailable, require_real_run
from apps.backend.src.modules.media.application.image_ingestion import MAX_IMAGE_BYTES, UploadTooLarge, copy_upload, normalize_image

router = APIRouter(tags=["Inference"])


async def _resolve_checkpoint(project_id: str, model_version_id: Optional[str], training_run_id: Optional[str], db: AsyncSession):
    if model_version_id and training_run_id:
        raise HTTPException(400, "Choose either a registered model or a training run.")
    if model_version_id:
        model = await db.get(ModelVersion, model_version_id)
        if model is None or model.project_id != project_id:
            raise HTTPException(status_code=404, detail="Model version not found in this project")
    elif not training_run_id:
        model = (await db.execute(
            select(ModelVersion).where(ModelVersion.project_id == project_id, ModelVersion.stage == "Production")
            .order_by(ModelVersion.version.desc()).limit(1)
        )).scalars().first()
    else:
        model = None

    if model:
        run = await db.get(TrainingRun, model.training_run_id)
    elif training_run_id:
        run = await db.get(TrainingRun, training_run_id)
        if run is None or run.project_id != project_id:
            raise HTTPException(status_code=404, detail="Training run not found in this project")
    else:
        run = (await db.execute(
            select(TrainingRun).where(
                TrainingRun.project_id == project_id, TrainingRun.status == "completed",
                TrainingRun.execution_mode == "real",
            ).order_by(TrainingRun.created_at.desc()).limit(1)
        )).scalars().first()

    return _verified_checkpoint(run), project_id, model.id if model else None, run.id


def _verified_checkpoint(run) -> str:
    try:
        return str(require_real_run(run))
    except MLUnavailable as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


async def predict(image_path, checkpoint, class_map, default_id, *, demo_mode=False):
    try:
        return await asyncio.to_thread(
            run_image_inference, image_path, checkpoint, class_map, default_id, demo_mode=demo_mode,
        )
    except MLUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


def prepare_inference_image(source, directory):
    staging = directory / "upload"
    copy_upload(source, staging, MAX_IMAGE_BYTES)
    _, _, suffix, _, _ = normalize_image(staging)
    path = directory / f"image{suffix}"
    staging.replace(path)
    return str(path)


async def predict_upload(file, checkpoint, classes, default_id, *, demo_mode=False):
    if file.size is not None and file.size > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Choose an image no larger than 64 MiB.")
    with TemporaryDirectory(prefix="visionstudio-inference-") as directory:
        try:
            path = await asyncio.to_thread(prepare_inference_image, file.file, Path(directory))
        except UploadTooLarge as exc:
            raise HTTPException(413, "Choose an image no larger than 64 MiB.") from exc
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise HTTPException(422, "Choose a readable JPEG, PNG, WebP, or BMP image.") from exc
        return await predict(path, checkpoint, classes, default_id, demo_mode=demo_mode)


async def _project_class_map(project_id: str, db: AsyncSession):
    proj = (await db.execute(select(Project).where(Project.id == project_id).options(selectinload(Project.classes)))).scalars().first()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")
    cmap = {c.id: c.name for c in proj.classes}
    default_id = proj.classes[0].id if proj.classes else None
    return cmap, default_id


@router.post("/projects/{project_id}/infer/image", response_model=InferenceImageResponse)
async def infer_image(
    project_id: str,
    model_version_id: Optional[str] = None,
    training_run_id: Optional[str] = None,
    file: UploadFile = File(...),
    demo_mode: bool = False,
    db: AsyncSession = Depends(get_db),
):
    ckpt, pid, mv_id, run_id = (None, project_id, None, None) if demo_mode else await _resolve_checkpoint(project_id, model_version_id, training_run_id, db)
    cmap, default_id = await _project_class_map(pid, db)
    dets, latency = await predict_upload(file, ckpt, cmap, default_id, demo_mode=demo_mode)
    return await _inference_result(db, pid, mv_id, run_id, dets, latency, demo_mode)


@router.post("/media/{media_id}/infer", response_model=InferenceImageResponse)
async def infer_stored_media(
    media_id: str, model_version_id: Optional[str] = None, training_run_id: Optional[str] = None,
    demo_mode: bool = False, db: AsyncSession = Depends(get_db),
):
    media = await db.get(MediaAsset, media_id)
    if not media:
        raise HTTPException(status_code=404, detail="Media not found")
    if not Path(media.file_path).is_file():
        raise HTTPException(404, "The saved image file is missing.")
    if demo_mode:
        ckpt, pid, mv_id, run_id = None, media.project_id, None, None
    else:
        ckpt, pid, mv_id, run_id = await _resolve_checkpoint(media.project_id, model_version_id, training_run_id, db)
    cmap, default_id = await _project_class_map(pid, db)
    dets, latency = await predict(media.file_path, ckpt, cmap, default_id, demo_mode=demo_mode)
    return await _inference_result(db, pid, mv_id, run_id, dets, latency, demo_mode, media_id)


async def _inference_result(db, project_id, model_id, run_id, detections, latency, demo_mode=False, media_id=None):
    dets = [InferenceDetection(**d) for d in detections]
    receipt = None
    if not demo_mode:
        conf_mean = sum(d.confidence for d in dets) / len(dets) if dets else 0.0
        db.add(InferenceLog(project_id=project_id, model_version_id=model_id, training_run_id=run_id,
                            latency_ms=latency, num_detections=len(dets), conf_mean=conf_mean))
        await db.commit()
        if media_id and 0 < len(dets) <= 3000:
            receipt = sign_predictions(media_id, [d.model_dump() for d in dets])
    return InferenceImageResponse(
        detections=dets, latency_ms=round(latency, 1), model_version_id=model_id,
        execution_mode="demo" if demo_mode else "real", labeling_receipt=receipt,
    )


@router.post("/media/{media_id}/infer/sliced", response_model=InferenceImageResponse)
async def infer_stored_media_sliced(
    media_id: str,
    model_version_id: Optional[str] = None,
    training_run_id: Optional[str] = None,
    slice_height: int = Query(640, ge=128, le=4096),
    slice_width: int = Query(640, ge=128, le=4096),
    overlap_ratio: float = Query(0.2, ge=0, le=0.5),
    db: AsyncSession = Depends(get_db),
):
    """Run real inference on image crops and merge results in image pixel coordinates."""
    media = await db.get(MediaAsset, media_id)
    if not media:
        raise HTTPException(status_code=404, detail="Media not found")
    if not Path(media.file_path).is_file():
        raise HTTPException(404, "The saved image file is missing.")
    checkpoint, project_id, model_id, run_id = await _resolve_checkpoint(
        media.project_id, model_version_id, training_run_id, db,
    )
    classes, default_id = await _project_class_map(project_id, db)
    try:
        detections, latency = await asyncio.to_thread(
            run_sliced_inference, media.file_path, checkpoint, classes, default_id,
            slice_width, slice_height, overlap_ratio,
        )
    except MLUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    return await _inference_result(db, project_id, model_id, run_id, detections, latency)


@router.post("/media/{media_id}/annotations/from-inference", response_model=List[AnnotationResponse])
async def send_inference_to_labeling(media_id: str, body: InferenceLabelRequest, db: AsyncSession = Depends(get_db)):
    """Save predictions issued by real inference for this specific image."""
    from sqlalchemy.exc import IntegrityError

    media = await db.get(MediaAsset, media_id)
    if not media:
        raise HTTPException(status_code=404, detail="Media not found")
    detections = [d.model_dump() for d in body.detections]
    if not verify_predictions(media_id, detections, body.receipt):
        raise HTTPException(status_code=409, detail="Run real inference on this image again before sending predictions to labeling.")
    class_map, _ = await _project_class_map(media.project_id, db)
    candidates = {}
    for index, detection in enumerate(body.detections):
        if detection.confidence < body.confidence or detection.class_id not in class_map:
            continue
        annotation_id = str(uuid5(NAMESPACE_URL, f"visionstudio:{body.receipt}:{index}"))
        candidates[annotation_id] = detection
    existing_rows = (await db.scalars(select(Annotation).where(Annotation.id.in_(candidates)))).all() if candidates else []
    existing_by_id = {row.id: row for row in existing_rows}
    created = []
    for annotation_id, detection in candidates.items():
        existing = existing_by_id.get(annotation_id)
        if existing:
            created.append(existing)
            continue
        bbox = detection.bbox
        annotation = Annotation(
            id=annotation_id, media_id=media_id, project_class_id=detection.class_id,
            annotation_type="box", coordinates=bbox, bbox=bbox,
            area=bbox["w"] * bbox["h"], is_model_generated=True,
        )
        db.add(annotation)
        created.append(annotation)
    if len(existing_rows) < len(candidates):
        media.annotation_status = "in_progress"
    try:
        await db.commit()
    except IntegrityError as error:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Another request changed these labels. Reload the image and retry.") from error
    return created


@router.post("/api-keys", response_model=ApiKeyResponse)
async def create_api_key(body: ApiKeyCreate, db: AsyncSession = Depends(get_db)):
    raw, digest, prefix = generate_api_key()
    row = ApiKey(name=body.name, key_hash=digest, prefix=prefix)
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return ApiKeyResponse(id=row.id, name=row.name, prefix=row.prefix, raw_key=raw, created_at=row.created_at)


@router.get("/api-keys", response_model=List[ApiKeyResponse])
async def list_api_keys(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(ApiKey).order_by(ApiKey.created_at.desc()))).scalars().all()
    return [ApiKeyResponse(id=r.id, name=r.name, prefix=r.prefix, created_at=r.created_at) for r in rows]


async def _require_api_key(x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"), authorization: Optional[str] = Header(default=None), db: AsyncSession = None):
    token = x_api_key or (authorization.replace("Bearer ", "") if authorization else None)
    if not token:
        raise HTTPException(status_code=401, detail="Missing API key")
    digest = hash_key(token)
    row = (await db.execute(select(ApiKey).where(ApiKey.key_hash == digest))).scalars().first()
    if not row:
        raise HTTPException(status_code=401, detail="Invalid API key")
    return row


@router.post("/v1/models/{model_version_id}/predict", response_model=InferenceImageResponse)
async def public_predict(model_version_id: str, file: UploadFile = File(...), db: AsyncSession = Depends(get_db), x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"), authorization: Optional[str] = Header(default=None)):
    await _require_api_key(x_api_key, authorization, db)
    mv = (await db.execute(select(ModelVersion).where(ModelVersion.id == model_version_id))).scalars().first()
    if not mv:
        raise HTTPException(status_code=404, detail="Model not found")
    run = (await db.execute(select(TrainingRun).where(TrainingRun.id == mv.training_run_id))).scalars().first()
    ckpt = _verified_checkpoint(run)
    cmap, default_id = await _project_class_map(mv.project_id, db)
    dets, latency = await predict_upload(file, ckpt, cmap, default_id)
    return await _inference_result(db, mv.project_id, mv.id, run.id, dets, latency)


@router.get("/models/{model_version_id}/usage", response_model=InferenceUsageResponse)
async def model_usage(model_version_id: str, db: AsyncSession = Depends(get_db)):
    logs = (await db.execute(select(InferenceLog).where(InferenceLog.model_version_id == model_version_id).order_by(InferenceLog.created_at.desc()).limit(500))).scalars().all()
    total = len(logs)
    lat_sorted = sorted(l.latency_ms for l in logs)
    p95 = lat_sorted[int(0.95 * len(lat_sorted))] if lat_sorted else 0.0
    avg_conf = sum(l.conf_mean for l in logs) / len(logs) if logs else 0.0
    # bucket by day
    buckets: dict = {}
    for l in logs:
        day = l.created_at.date().isoformat() if l.created_at else "unknown"
        b = buckets.setdefault(day, {"requests": 0, "lat": [], "det": []})
        b["requests"] += 1
        b["lat"].append(l.latency_ms)
        b["det"].append(l.num_detections)
    points = [{"date": k, "requests": v["requests"], "avg_latency_ms": round(sum(v["lat"])/len(v["lat"]),1) if v["lat"] else 0, "avg_detections": round(sum(v["det"])/len(v["det"]),2) if v["det"] else 0} for k, v in sorted(buckets.items())]
    return InferenceUsageResponse(total_requests=total, p95_latency_ms=round(p95,1), avg_confidence=round(avg_conf,3), points=points)
