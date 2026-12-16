import asyncio
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import shutil
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import noload

from apps.backend.src.database.session import get_db
from apps.backend.src.shared.models import CameraRecord, InferenceJob, InferenceLog, MediaAsset
from apps.backend.src.modules.inference.infrastructure.checkpoint_catalog import project_class_map, resolve_checkpoint
from apps.backend.src.modules.inference.application.prediction_service import predict
from apps.backend.src.shared.schemas import InputModel, ResourceId
from apps.backend.src.modules.inference.infrastructure.camera_service import CameraService
from apps.backend.src.modules.media.application.image_ingestion import IMAGE_FORMATS
from apps.backend.src.modules.inference.application.inference_sources import (
    MAX_VIDEO_SAMPLES, VIDEO_SUFFIXES, SourceUnavailable, capture_frame, save_video, video_samples,
)
from apps.backend.src.modules.mlops.application.model_evaluation import checksum

router = APIRouter(prefix="/projects/{project_id}/inference-jobs", tags=["Inference jobs"])
STORAGE = Path("storage/inference-jobs").resolve()
IMAGE_SUFFIXES = {mime: suffix for suffix, mime in IMAGE_FORMATS.values()}


class JobModel(InputModel):
    model_version_id: ResourceId | None = None
    demo_mode: bool = False


class ImageJobRequest(JobModel):
    media_ids: list[ResourceId] = Field(min_length=1, max_length=MAX_VIDEO_SAMPLES)


class CameraJobRequest(JobModel):
    camera_id: ResourceId
    frames: int = Field(ge=1, le=30)


class JobStep(InputModel):
    cursor: int = Field(ge=0, le=MAX_VIDEO_SAMPLES)


def job_report(job, *, include_results=False):
    report = dict(
        id=job.id, source=job.source, name=job.name, cursor=job.cursor, total=job.total,
        execution_mode="demo" if job.model["demo_mode"] else "real",
        model_version_id=job.model["model_version_id"], training_run_id=job.model["training_run_id"],
        created_at=job.created_at,
    )
    if include_results:
        report["results"] = [{key: value for key, value in row.items() if key != "frame"} for row in job.results]
    return report


async def frozen_model(db, project_id, body):
    classes, default = await project_class_map(project_id, db)
    checkpoint_sha = model_id = run_id = None
    if not body.demo_mode:
        checkpoint, _, model_id, run_id = await resolve_checkpoint(project_id, body.model_version_id, None, db)
        try:
            checkpoint_sha = await asyncio.to_thread(checksum, checkpoint)
        except OSError as exc:
            raise HTTPException(409, "The checkpoint could not be read.") from exc
    return dict(demo_mode=body.demo_mode, model_version_id=model_id, training_run_id=run_id,
                sha256=checkpoint_sha, classes=classes, default_id=default)


async def write_job(db, job):
    db.add(job)
    await db.commit()
    return job_report(job, include_results=True)


async def project_camera(db, project_id, camera_id):
    camera = await db.get(CameraRecord, camera_id)
    if camera is None or camera.project_id != project_id:
        raise HTTPException(404, "Camera not found in this project.")
    if not CameraService.validate_stream_url(camera.rtsp_url):
        raise HTTPException(422, "Configure a valid RTSP or HTTP camera stream.")
    return camera


@router.post("/images", status_code=201)
async def create_image_job(project_id: str, body: ImageJobRequest, db: Annotated[AsyncSession, Depends(get_db)]):
    if len(set(body.media_ids)) != len(body.media_ids):
        raise HTTPException(422, "Choose each image once.")
    model = await frozen_model(db, project_id, body)
    rows = await db.scalars(select(MediaAsset).where(
        MediaAsset.project_id == project_id, MediaAsset.id.in_(body.media_ids),
    ).options(noload(MediaAsset.project), noload(MediaAsset.annotations)))
    assets = {row.id: (row.filename, row.file_path) for row in rows}
    if len(assets) != len(body.media_ids):
        raise HTTPException(404, "One or more images are unavailable in this project.")

    def capture_inputs():
        return [
            dict(id=media_id, name=assets[media_id][0], sha256=checksum(assets[media_id][1]))
            for media_id in body.media_ids
        ]

    try:
        inputs = await asyncio.to_thread(capture_inputs)
    except OSError as exc:
        raise HTTPException(409, "One or more image files could not be read.") from exc
    return await write_job(db, InferenceJob(
        project_id=project_id, source="images", name=f"{len(inputs)} project images",
        inputs={"images": inputs}, model=model, total=len(inputs),
    ))


@router.post("/video", status_code=201)
async def create_video_job(
    project_id: str, file: Annotated[UploadFile, File()], db: Annotated[AsyncSession, Depends(get_db)],
    every_seconds: Annotated[float, Form(ge=0.1, le=3600)] = 1.0,
    model_version_id: Annotated[str | None, Form()] = None, demo_mode: Annotated[bool, Form()] = False,
):
    name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    suffix = Path(name).suffix.lower()
    if suffix not in VIDEO_SUFFIXES:
        raise HTTPException(422, "Choose an MP4, MOV, AVI, WebM or MKV video.")
    model = await frozen_model(db, project_id, JobModel(model_version_id=model_version_id, demo_mode=demo_mode))
    await db.rollback()
    job_id = str(uuid4())
    directory = STORAGE / job_id
    source = f"source{suffix}"
    try:
        directory.mkdir(parents=True)
        await asyncio.to_thread(save_video, file.file, directory / source)
        inputs = await asyncio.to_thread(video_samples, directory / source, every_seconds)
        inputs["source"] = source
        return await write_job(db, InferenceJob(
            id=job_id, project_id=project_id, source="video", name=name[:255],
            inputs=inputs, model=model, total=len(inputs["frames"]),
        ))
    except (OSError, ValueError) as exc:
        shutil.rmtree(directory, ignore_errors=True)
        message = str(exc) if isinstance(exc, ValueError) else "Could not store the uploaded video."
        raise HTTPException(422, message) from exc
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise


@router.post("/camera", status_code=201)
async def create_camera_job(project_id: str, body: CameraJobRequest, db: Annotated[AsyncSession, Depends(get_db)]):
    model = await frozen_model(db, project_id, body)
    camera = await project_camera(db, project_id, body.camera_id)
    return await write_job(db, InferenceJob(
        project_id=project_id, source="camera", name=camera.name,
        inputs={"camera_id": camera.id, "stream_sha256": sha256(camera.rtsp_url.encode()).hexdigest()},
        model=model, total=body.frames,
    ))


@router.get("")
async def list_jobs(project_id: str, db: Annotated[AsyncSession, Depends(get_db)]):
    jobs = await db.scalars(select(InferenceJob).where(InferenceJob.project_id == project_id)
                            .order_by(InferenceJob.created_at.desc(), InferenceJob.id.desc()).limit(30))
    return [job_report(job) for job in jobs]


async def read_job(db, project_id, job_id):
    job = await db.get(InferenceJob, job_id, populate_existing=True)
    if job is None or job.project_id != project_id:
        raise HTTPException(404, "Inference job not found in this project.")
    return job


@router.get("/{job_id}")
async def get_job(project_id: str, job_id: str, db: Annotated[AsyncSession, Depends(get_db)]):
    return job_report(await read_job(db, project_id, job_id), include_results=True)


@router.get("/{job_id}/frames/{index}")
async def get_frame(project_id: str, job_id: str, index: int, db: Annotated[AsyncSession, Depends(get_db)]):
    job = await read_job(db, project_id, job_id)
    if 0 <= index < job.cursor:
        frame = job.results[index].get("frame")
        if frame:
            path = STORAGE / job.id / frame
            if path.is_file():
                return FileResponse(path)
    raise HTTPException(404, "Captured frame not found.")


async def next_input(db, job):
    index = job.cursor
    inputs = job.inputs
    if job.source == "images":
        image = inputs["images"][index]
        media = await db.get(MediaAsset, image["id"])
        available = media is not None and media.project_id == job.project_id
        path = Path(media.file_path) if available else None
        suffix = IMAGE_SUFFIXES.get(media.mime_type) if available else None
        return dict(name=image["name"], media_id=image["id"]), path, image["sha256"], None, suffix
    if job.source == "video":
        frame = inputs["frames"][index]
        seconds = frame / inputs["fps"]
        return dict(name=f"Frame {frame}", timestamp_seconds=round(seconds, 3)), STORAGE / job.id / inputs["source"], None, frame, ".jpg"
    camera = await project_camera(db, job.project_id, inputs["camera_id"])
    if sha256(camera.rtsp_url.encode()).hexdigest() != inputs["stream_sha256"]:
        raise HTTPException(409, "The configured camera changed. Create a new inference job.")
    return dict(name=f"Capture {index + 1}"), camera.rtsp_url, None, None, ".jpg"


def copy_image_sample(source, destination, digest):
    shutil.copyfile(source, destination)
    return checksum(destination) == digest


@router.post("/{job_id}/step")
async def run_step(project_id: str, job_id: str, body: JobStep, db: Annotated[AsyncSession, Depends(get_db)]):
    job = await read_job(db, project_id, job_id)
    if body.cursor != job.cursor or job.cursor >= job.total:
        return job_report(job, include_results=True)
    index, source, model, existing = job.cursor, job.source, job.model, job.results
    metadata, input_path, input_sha, video_frame, suffix = await next_input(db, job)
    checkpoint = None
    if not model["demo_mode"]:
        checkpoint, _, _, run_id = await resolve_checkpoint(
            project_id, model["model_version_id"],
            None if model["model_version_id"] else model["training_run_id"], db,
        )
        try:
            if run_id != model["training_run_id"] or await asyncio.to_thread(checksum, checkpoint) != model["sha256"]:
                raise HTTPException(409, "The saved checkpoint changed. Create a new inference job.")
        except OSError as exc:
            raise HTTPException(409, "The saved checkpoint is unavailable.") from exc
    # Release the database transaction during capture and model execution.
    await db.rollback()
    result = dict(index=index, **metadata)
    frame_path = None
    committed = False
    try:
        if suffix and input_path:
            directory = STORAGE / job_id
            directory.mkdir(parents=True, exist_ok=True)
            frame_path = directory / f"{index}-{uuid4()}{suffix}"
        if source == "images":
            try:
                if frame_path is None or not await asyncio.to_thread(copy_image_sample, input_path, frame_path, input_sha):
                    result["error"] = "The original image is missing or has changed."
            except OSError:
                result["error"] = "The original image could not be read."
        else:
            try:
                await asyncio.to_thread(capture_frame, input_path, frame_path, video_frame)
                if source == "camera":
                    result["captured_at"] = datetime.now(timezone.utc).isoformat()
            except SourceUnavailable as exc:
                if source == "camera":
                    raise HTTPException(503, "Camera is unavailable. Resume to retry this capture.") from exc
                result["error"] = str(exc)

        if "error" not in result:
            detections, latency = await predict(
                str(frame_path), checkpoint, model["classes"], model["default_id"], demo_mode=model["demo_mode"],
            )
            result.update(detections=detections, latency_ms=latency, frame=frame_path.name, has_frame=True)
        changed = await db.execute(update(InferenceJob).where(
            InferenceJob.id == job_id, InferenceJob.project_id == project_id, InferenceJob.cursor == index,
        ).values(cursor=index + 1, results=[*existing, result]))
        if changed.rowcount == 1 and "detections" in result and not model["demo_mode"]:
            db.add(InferenceLog(
                project_id=project_id, training_run_id=model["training_run_id"], model_version_id=model["model_version_id"],
                latency_ms=latency, num_detections=len(detections),
                conf_mean=sum(item["confidence"] for item in detections) / len(detections) if detections else 0,
            ))
        await db.commit()
        committed = changed.rowcount == 1 and bool(result.get("has_frame"))
    finally:
        if frame_path is not None and not committed:
            frame_path.unlink(missing_ok=True)
    return job_report(await read_job(db, project_id, job_id), include_results=True)
