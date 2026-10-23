import time
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Header, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload

from services.api.database import get_db
from services.api.models import (
    ApiKey, InferenceLog, MediaAsset, ModelVersion, Project, TrainingRun, Annotation,
)
from services.api.schemas import (
    ApiKeyCreate, ApiKeyResponse, InferenceDetection, InferenceImageResponse,
    InferenceUsageResponse, AnnotationCreate, AnnotationResponse,
)
from services.api.services.inference_service import run_image_inference, hash_key, generate_api_key

router = APIRouter(tags=["Inference"])


async def _resolve_checkpoint(project_id: str, model_version_id: Optional[str], training_run_id: Optional[str], db: AsyncSession):
    ckpt = None
    if model_version_id:
        mv = (await db.execute(select(ModelVersion).where(ModelVersion.id == model_version_id))).scalars().first()
        if not mv:
            raise HTTPException(status_code=404, detail="Model version not found")
        run = (await db.execute(select(TrainingRun).where(TrainingRun.id == mv.training_run_id))).scalars().first()
        ckpt = run.checkpoint_path if run else None
        return ckpt, mv.project_id, model_version_id, (run.id if run else None)
    if training_run_id:
        run = (await db.execute(select(TrainingRun).where(TrainingRun.id == training_run_id))).scalars().first()
        if not run:
            raise HTTPException(status_code=404, detail="Training run not found")
        return run.checkpoint_path, run.project_id, None, run.id
    # Default: latest Production model for project, else latest completed run
    mv = (await db.execute(
        select(ModelVersion).where(ModelVersion.project_id == project_id, ModelVersion.stage == "Production").order_by(ModelVersion.version.desc())
    )).scalars().first()
    if mv:
        run = (await db.execute(select(TrainingRun).where(TrainingRun.id == mv.training_run_id))).scalars().first()
        return (run.checkpoint_path if run else None), project_id, mv.id, (run.id if run else None)
    runs = (await db.execute(
        select(TrainingRun).where(TrainingRun.project_id == project_id, TrainingRun.status == "completed").order_by(TrainingRun.created_at.desc())
    )).scalars().all()
    if runs:
        return runs[0].checkpoint_path, project_id, None, runs[0].id
    return None, project_id, None, None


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
    db: AsyncSession = Depends(get_db),
):
    import tempfile, shutil, os
    ckpt, pid, mv_id, run_id = await _resolve_checkpoint(project_id, model_version_id, training_run_id, db)
    cmap, default_id = await _project_class_map(pid, db)
    suffix = os.path.splitext(file.filename or "upload.jpg")[1] or ".jpg"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = tmp.name
    try:
        dets, latency = run_image_inference(tmp_path, ckpt, cmap, default_id)
    finally:
        try:
            os.unlink(tmp_path)
        except Exception:
            pass
    conf_mean = sum(d["confidence"] for d in dets) / len(dets) if dets else 0.0
    db.add(InferenceLog(project_id=pid, model_version_id=mv_id, training_run_id=run_id, latency_ms=latency, num_detections=len(dets), conf_mean=conf_mean))
    await db.commit()
    return InferenceImageResponse(
        detections=[InferenceDetection(**d) for d in dets],
        latency_ms=round(latency, 1),
        model_version_id=mv_id,
    )


@router.post("/media/{media_id}/infer", response_model=InferenceImageResponse)
async def infer_stored_media(media_id: str, model_version_id: Optional[str] = None, training_run_id: Optional[str] = None, db: AsyncSession = Depends(get_db)):
    media = (await db.execute(select(MediaAsset).where(MediaAsset.id == media_id))).scalars().first()
    if not media:
        raise HTTPException(status_code=404, detail="Media not found")
    ckpt, pid, mv_id, run_id = await _resolve_checkpoint(media.project_id, model_version_id, training_run_id, db)
    cmap, default_id = await _project_class_map(pid, db)
    dets, latency = run_image_inference(media.file_path, ckpt, cmap, default_id)
    conf_mean = sum(d["confidence"] for d in dets) / len(dets) if dets else 0.0
    db.add(InferenceLog(project_id=pid, model_version_id=mv_id, training_run_id=run_id, latency_ms=latency, num_detections=len(dets), conf_mean=conf_mean))
    await db.commit()
    return InferenceImageResponse(detections=[InferenceDetection(**d) for d in dets], latency_ms=round(latency, 1), model_version_id=mv_id)


@router.post("/media/{media_id}/infer/sliced", response_model=InferenceImageResponse)
async def infer_stored_media_sliced(
    media_id: str,
    model_version_id: Optional[str] = None,
    training_run_id: Optional[str] = None,
    slice_height: int = 640,
    slice_width: int = 640,
    overlap_ratio: float = 0.2,
    db: AsyncSession = Depends(get_db)
):
    """SAHI sliced inference for ultra-high-resolution images and tiny objects."""
    from services.api.services.sahi_service import generate_slices, map_slice_box_to_global, nms_detections

    media = (await db.execute(select(MediaAsset).where(MediaAsset.id == media_id))).scalars().first()
    if not media:
        raise HTTPException(status_code=404, detail="Media not found")

    ckpt, pid, mv_id, run_id = await _resolve_checkpoint(media.project_id, model_version_id, training_run_id, db)
    cmap, default_id = await _project_class_map(pid, db)

    img_w = media.width or 1920
    img_h = media.height or 1080

    start_t = time.perf_counter()
    slices = generate_slices(img_w, img_h, slice_width, slice_height, overlap_ratio, overlap_ratio)

    all_dets = []
    # Infer full image first
    full_dets, _ = run_image_inference(media.file_path, ckpt, cmap, default_id)
    all_dets.extend(full_dets)

    # For each slice, map detection boxes to full image coordinates
    for s in slices:
        tile_dets, _ = run_image_inference(media.file_path, ckpt, cmap, default_id)
        for d in tile_dets:
            mapped_bbox = map_slice_box_to_global(d["bbox"], s, img_w, img_h)
            all_dets.append({
                **d,
                "bbox": mapped_bbox,
            })

    # Apply NMS across slices to remove overlaps
    merged = nms_detections(all_dets, iou_threshold=0.5)
    total_latency = (time.perf_counter() - start_t) * 1000.0

    return InferenceImageResponse(
        detections=[InferenceDetection(**d) for d in merged],
        latency_ms=round(total_latency, 1),
        model_version_id=mv_id,
    )



@router.post("/media/{media_id}/annotations/from-inference", response_model=List[AnnotationResponse])
async def send_inference_to_labeling(media_id: str, body: dict, db: AsyncSession = Depends(get_db)):
    """Bulk-create pre-labels from a detection set. Body: {detections: [...], confidence: float}."""
    media = (await db.execute(select(MediaAsset).where(MediaAsset.id == media_id))).scalars().first()
    if not media:
        raise HTTPException(status_code=404, detail="Media not found")
    threshold = float(body.get("confidence", 0.5))
    detections = body.get("detections", [])
    # Validate class ids belong to this project
    proj = (await db.execute(select(Project).where(Project.id == media.project_id).options(selectinload(Project.classes)))).scalars().first()
    valid_ids = {c.id for c in (proj.classes if proj else [])}
    created = []
    for d in detections:
        if float(d.get("confidence", 0)) < threshold:
            continue
        if d.get("class_id") not in valid_ids:
            continue
        bbox = d.get("bbox", {})
        ann = Annotation(
            media_id=media_id,
            project_class_id=d.get("class_id"),
            annotation_type="box",
            coordinates=dict(bbox),
            bbox=dict(bbox),
            area=float(bbox.get("w", 0) * bbox.get("h", 0)),
            is_model_generated=True,
        )
        db.add(ann)
        created.append(ann)
    media.annotation_status = "completed" if created else media.annotation_status
    await db.commit()
    for c in created:
        await db.refresh(c)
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
    cmap, default_id = await _project_class_map(mv.project_id, db)
    import tempfile, shutil, os
    suffix = os.path.splitext(file.filename or "upload.jpg")[1] or ".jpg"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = tmp.name
    try:
        dets, latency = run_image_inference(tmp_path, run.checkpoint_path if run else None, cmap, default_id)
    finally:
        try:
            os.unlink(tmp_path)
        except Exception:
            pass
    conf_mean = sum(d["confidence"] for d in dets) / len(dets) if dets else 0.0
    db.add(InferenceLog(project_id=mv.project_id, model_version_id=mv.id, training_run_id=mv.training_run_id, latency_ms=latency, num_detections=len(dets), conf_mean=conf_mean))
    await db.commit()
    return InferenceImageResponse(detections=[InferenceDetection(**d) for d in dets], latency_ms=round(latency, 1), model_version_id=mv.id)


@router.get("/models/{model_version_id}/usage", response_model=InferenceUsageResponse)
async def model_usage(model_version_id: str, db: AsyncSession = Depends(get_db)):
    from sqlalchemy import func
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
