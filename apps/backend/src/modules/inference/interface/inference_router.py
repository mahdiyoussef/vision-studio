import asyncio
from pathlib import Path
from typing import List, Optional
from uuid import NAMESPACE_URL, uuid5

from apps.backend.src.database.session import get_db
from apps.backend.src.modules.inference.application.inference_service import (
    generate_api_key,
    hash_key,
    run_sliced_inference,
    sign_predictions,
    verify_predictions,
)
from apps.backend.src.modules.inference.application.prediction_service import (
    predict,
    predict_upload,
)
from apps.backend.src.modules.inference.infrastructure.checkpoint_catalog import (
    _verified_checkpoint,
    project_class_map,
    resolve_checkpoint,
)
from apps.backend.src.modules.training.infrastructure.ml_execution import (
    MLUnavailable,
)
from apps.backend.src.shared.models import (
    Annotation,
    ApiKey,
    InferenceLog,
    MediaAsset,
    ModelVersion,
    TrainingRun,
)
from apps.backend.src.shared.schemas import (
    AnnotationResponse,
    ApiKeyCreate,
    ApiKeyResponse,
    InferenceDetection,
    InferenceImageResponse,
    InferenceLabelRequest,
    InferenceUsageResponse,
)
from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

router = APIRouter(tags=["Inference"])


@router.post("/projects/{project_id}/infer/image", response_model=InferenceImageResponse)
async def infer_image(
    project_id: str,
    model_version_id: Optional[str] = None,
    training_run_id: Optional[str] = None,
    file: UploadFile = File(...),
    demo_mode: bool = False,
    db: AsyncSession = Depends(get_db),
):
    ckpt, pid, mv_id, run_id = (None, project_id, None, None) if demo_mode else await resolve_checkpoint(project_id, model_version_id, training_run_id, db)
    cmap, default_id = await project_class_map(pid, db)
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
        ckpt, pid, mv_id, run_id = await resolve_checkpoint(media.project_id, model_version_id, training_run_id, db)
    cmap, default_id = await project_class_map(pid, db)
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
    checkpoint, project_id, model_id, run_id = await resolve_checkpoint(
        media.project_id, model_version_id, training_run_id, db,
    )
    classes, default_id = await project_class_map(project_id, db)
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
    class_map, _ = await project_class_map(media.project_id, db)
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
    cmap, default_id = await project_class_map(mv.project_id, db)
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
