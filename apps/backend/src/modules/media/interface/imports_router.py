"""Preview, apply, and resume a staged image import."""

import asyncio
import shutil
from pathlib import Path
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, uuid4, uuid5
from zipfile import BadZipFile

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from PIL import Image
from pydantic import Field, StringConstraints, ValidationError
from apps.backend.src.database.session import get_db
from apps.backend.src.shared.models import MediaAsset, MediaImportSession, Project
from apps.backend.src.shared.schemas import InputModel
from apps.backend.src.modules.media.application.image_ingestion import MAX_FILES, file_checksum, manifest_path, staged_preview
from apps.backend.src.modules.projects.application.project_classes import lock_project
from apps.backend.src.modules.inference.application.inference_sources import (
    VIDEO_SUFFIXES,
    capture_frame,
    save_video,
    video_samples,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/projects/{project_id}/imports", tags=["Dataset import"])
STAGING = Path("storage", "imports").resolve()
STORAGE = Path("storage").resolve()
BATCH_SIZE = 8
MANIFEST_LIMIT = 2 * 1024 * 1024
ReceiptText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
GroupName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class IntakeHints(InputModel):
    capture_group: GroupName | None = None
    split_hint: Literal["train", "validation", "test"] | None = None


class IntakeReceipt(IntakeHints):
    source: ReceiptText | None = None
    license: ReceiptText | None = None


class IntakeManifest(IntakeReceipt):
    version: Literal[1]
    files: dict[str, IntakeHints] = Field(default_factory=dict, max_length=MAX_FILES)


async def _intake_metadata(receipt: str | None, manifest: UploadFile | None):
    hints = {}
    metadata = {}
    try:
        if manifest is not None:
            payload = await manifest.read(MANIFEST_LIMIT + 1)
            if len(payload) > MANIFEST_LIMIT:
                raise HTTPException(413, "Use an intake manifest smaller than 2 MiB.")
            parsed = IntakeManifest.model_validate_json(payload)
            for filename, item in parsed.files.items():
                name = manifest_path(filename)
                if name in hints:
                    raise ValueError("Use unique relative paths in the intake manifest.")
                hints[name] = item.model_dump(exclude_none=True)
            metadata = parsed.model_dump(exclude={"files", "version"}, exclude_none=True)
        if receipt:
            metadata.update(IntakeReceipt.model_validate_json(receipt).model_dump(exclude_none=True))
    except ValidationError:
        raise HTTPException(
            422, "Use a version 1 JSON manifest with a files object and valid source, license, capture group, or split hints.",
        ) from None
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    return metadata, hints


def _apply_hints(entries, metadata, hints):
    defaults = {key: metadata[key] for key in ("capture_group", "split_hint") if key in metadata}
    unmatched = set(hints)
    for row in entries:
        try:
            path = manifest_path(row["name"])
        except ValueError:
            continue
        unmatched.discard(path)
        row.update(defaults)
        row.update(hints.get(path, {}))
    entries.extend(
        {"name": name, "status": "skipped", "reason": "Listed in the manifest but missing from the upload.", **hints[name]}
        for name in sorted(unmatched)
    )


def _report(job: MediaImportSession):
    public_entries = [
        {key: value for key, value in row.items() if key != "staged_name"}
        for row in job.entries
    ]
    return {
        "id": job.id,
        "entries": public_entries,
        "remaining": sum(row["status"] == "ready" for row in job.entries),
        "created_at": job.created_at,
        "receipt": job.receipt,
        "skipped_bytes": sum(row.get("byte_size", 0) for row in job.entries if row["status"] in {"skipped", "duplicate"}),
    }


@router.post("/preview", status_code=201)
async def import_preview(
    project_id: str, files: Annotated[list[UploadFile], File(min_length=1, max_length=MAX_FILES)],
    db: Annotated[AsyncSession, Depends(get_db)], receipt: Annotated[str | None, Form(max_length=4096)] = None,
    manifest: Annotated[UploadFile | None, File()] = None,
):
    if await db.scalar(select(Project.id).where(Project.id == project_id)) is None:
        raise HTTPException(404, "Project not found.")
    job_id = str(uuid4())
    directory = STAGING / job_id
    metadata, hints = await _intake_metadata(receipt, manifest)
    try:
        entries = await asyncio.to_thread(
            staged_preview, [(file.filename or "", file.file, file.size) for file in files], directory, project_id,
        )
    except (BadZipFile, OSError, ValueError) as error:
        raise HTTPException(422, "Could not scan this import." if isinstance(error, OSError) else str(error)) from None
    try:
        ids = [row["media_id"] for row in entries if row["status"] == "ready"]
        existing = set((await db.scalars(select(MediaAsset.id).where(MediaAsset.id.in_(ids)))).all())
        for row in entries:
            if row["status"] == "ready" and row.get("media_id") in existing:
                row.update(status="duplicate", reason="Identical image already in this project.")
                (directory / row["staged_name"]).unlink(missing_ok=True)
        _apply_hints(entries, metadata, hints)
        filenames = [file.filename or "" for file in files]
        source_kind = ("manifest" if manifest is not None else "archive" if any(name.lower().endswith(".zip") for name in filenames)
                       else "folder" if any("/" in name for name in filenames) else "files")
        job = MediaImportSession(id=job_id, project_id=project_id, entries=entries,
                                 receipt={"version": 1, "kind": source_kind, **metadata})
        db.add(job)
        await db.commit()
        return _report(job)
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise


@router.get("")
async def import_sessions(project_id: str, db: Annotated[AsyncSession, Depends(get_db)]):
    jobs = (await db.scalars(
        select(MediaImportSession).where(MediaImportSession.project_id == project_id)
        .order_by(MediaImportSession.created_at.desc()).limit(20),
    )).all()
    return [_report(job) for job in jobs]


@router.post("/video/preview", status_code=201)
async def preview_video_import(
    project_id: str,
    file: Annotated[UploadFile, File()],
    db: Annotated[AsyncSession, Depends(get_db)],
    every_seconds: Annotated[float, Form(ge=0.1, le=3600)] = 1.0,
    receipt: Annotated[str | None, Form(max_length=4096)] = None,
):
    if await db.scalar(select(Project.id).where(Project.id == project_id)) is None:
        raise HTTPException(404, "Project not found.")
    metadata, _ = await _intake_metadata(receipt, None)
    name = (file.filename or "video").replace("\\", "/").rsplit("/", 1)[-1]
    suffix = Path(name).suffix.lower()
    if suffix not in VIDEO_SUFFIXES:
        raise HTTPException(422, "Choose an MP4, MOV, AVI, WebM or MKV video.")

    job_id = str(uuid4())
    directory = STAGING / job_id
    directory.mkdir(parents=True)
    source = directory / f"source{suffix}"
    try:
        await asyncio.to_thread(save_video, file.file, source)
        source_sha = await asyncio.to_thread(file_checksum, source)
        sampled = await asyncio.to_thread(video_samples, source, every_seconds)
    except (OSError, ValueError) as error:
        shutil.rmtree(directory, ignore_errors=True)
        raise HTTPException(422, str(error) if isinstance(error, ValueError) else "Could not store the video.") from error

    entries = []
    try:
        fps = float(sampled["fps"])
        for position, frame_index in enumerate(sampled["frames"]):
            staged_name = f"frame-{position:06d}.jpg"
            target = directory / staged_name
            await asyncio.to_thread(capture_frame, source, target, frame_index)
            stored_sha = await asyncio.to_thread(file_checksum, target)
            with Image.open(target) as image:
                width, height = image.size
            timestamp = round(frame_index / fps, 3)
            identity = f"vision-studio-video:{project_id}:{source_sha}:{every_seconds}:{frame_index}"
            media_id = str(uuid5(NAMESPACE_URL, identity))
            source_lineage = {
                "kind": "video",
                "source_name": name[:255],
                "source_sha256": source_sha,
                "frame_index": frame_index,
                "timestamp_seconds": timestamp,
                "fps": fps,
                "every_seconds": every_seconds,
            }
            entries.append({
                "name": f"{Path(name).stem}-frame-{position + 1:06d}.jpg",
                "filename": f"{Path(name).stem}-frame-{position + 1:06d}.jpg",
                "status": "ready",
                "media_id": media_id,
                "staged_name": staged_name,
                "sha256": stored_sha,
                "stored_sha256": stored_sha,
                "width": width,
                "height": height,
                "mime_type": "image/jpeg",
                "suffix": ".jpg",
                "byte_size": target.stat().st_size,
                "source_lineage": source_lineage,
            })
        existing = set((await db.scalars(
            select(MediaAsset.id).where(MediaAsset.id.in_([row["media_id"] for row in entries]))
        )).all())
        for row in entries:
            if row["media_id"] in existing:
                row.update(status="duplicate", reason="This video frame is already in this project.")
                (directory / row["staged_name"]).unlink(missing_ok=True)
        _apply_hints(entries, metadata, {})
        job = MediaImportSession(
            id=job_id,
            project_id=project_id,
            entries=entries,
            receipt={
                "version": 1,
                "kind": "video",
                "every_seconds": every_seconds,
                "frame_count": len(entries),
                "source_sha256": source_sha,
                **metadata,
            },
        )
        db.add(job)
        await db.commit()
        return _report(job)
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise


def _place_image(row: dict, source: Path, project_id: str):
    storage = STORAGE / project_id
    thumbs = STORAGE / "thumbnails" / project_id
    storage.mkdir(parents=True, exist_ok=True)
    thumbs.mkdir(parents=True, exist_ok=True)
    name = f"{row['media_id']}{row['suffix']}"
    path = storage / name
    thumbnail = thumbs / f"{row['media_id']}.png"
    pending = path.with_suffix(".staging")
    try:
        shutil.copyfile(source, pending)
        checksum = row.get("stored_sha256")
        if checksum and file_checksum(pending) != checksum:
            raise ValueError("Staged bytes changed. Scan the original file again.")
        with Image.open(pending) as image:
            image.thumbnail((200, 200))
            image.convert("RGBA").save(thumbnail, format="PNG")
        pending.replace(path)
    except Exception:
        thumbnail.unlink(missing_ok=True)
        raise
    finally:
        pending.unlink(missing_ok=True)
    return path, thumbnail


@router.post("/{session_id}/apply")
async def apply_import(project_id: str, session_id: str, db: Annotated[AsyncSession, Depends(get_db)]):
    published = []
    try:
        await lock_project(db, project_id)
        job = await db.scalar(
            select(MediaImportSession).where(MediaImportSession.id == session_id, MediaImportSession.project_id == project_id)
            .execution_options(populate_existing=True).with_for_update(),
        )
        if job is None:
            raise HTTPException(404, "Import session not found in this project.")
        entries = [dict(row) for row in job.entries]
        directory = STAGING / job.id
        committed = []
        for row in [item for item in entries if item["status"] == "ready"][:BATCH_SIZE]:
            source = directory / row["staged_name"]
            if await db.get(MediaAsset, row["media_id"]) is not None:
                row.update(status="duplicate", reason="Identical image already in this project.")
            else:
                try:
                    path, thumbnail = await asyncio.to_thread(_place_image, row, source, project_id)
                except (FileNotFoundError, ValueError) as error:
                    row.update(status="skipped", reason=str(error) if isinstance(error, ValueError)
                               else "Staged image is missing. Scan the original file again.")
                except OSError as error:
                    raise HTTPException(503, "Workspace storage is unavailable. Restore access and resume the import.") from error
                else:
                    published.extend((path, thumbnail))
                    db.add(MediaAsset(
                        id=row["media_id"], project_id=project_id, filename=row["filename"],
                        file_path=str(path), thumbnail_path=str(thumbnail), mime_type=row["mime_type"],
                        width=row["width"], height=row["height"], annotation_status="unannotated",
                        capture_group=row.get("capture_group"),
                        source_lineage=row.get("source_lineage"),
                    ))
                    row["status"] = "imported"
            committed.append(source)
        job.entries = entries
        await db.commit()
    except Exception:
        for path in published:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        await db.rollback()
        raise
    for file in committed:
        try:
            file.unlink(missing_ok=True)
        except OSError:
            pass
    if not any(row["status"] == "ready" for row in job.entries):
        source_files = list(directory.glob("source*"))
        for source_file in source_files:
            try:
                source_file.unlink(missing_ok=True)
            except OSError:
                pass
    return _report(job)
