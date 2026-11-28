"""Preview, apply, and resume a staged image import."""

import asyncio
import shutil
from pathlib import Path
from typing import Annotated
from uuid import uuid4
from zipfile import BadZipFile

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from PIL import Image
from services.api.database import get_db
from services.api.models import MediaAsset, MediaImportSession, Project
from services.api.services.image_ingestion import staged_preview
from services.api.services.project_classes import lock_project
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/projects/{project_id}/imports", tags=["Dataset import"])
STAGING = Path("storage", "imports").resolve()
STORAGE = Path("storage").resolve()
BATCH_SIZE = 8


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
    }


@router.post("/preview", status_code=201)
async def import_preview(
    project_id: str, files: Annotated[list[UploadFile], File()], db: Annotated[AsyncSession, Depends(get_db)],
):
    if await db.scalar(select(Project.id).where(Project.id == project_id)) is None:
        raise HTTPException(404, "Project not found.")
    job_id = str(uuid4())
    directory = STAGING / job_id
    try:
        entries = await asyncio.to_thread(
            staged_preview, [(file.filename or "", file.file) for file in files], directory, project_id,
        )
    except (BadZipFile, OSError, ValueError) as error:
        raise HTTPException(422, "Could not scan this import." if isinstance(error, OSError) else str(error)) from None
    try:
        ids = [row["media_id"] for row in entries if row["status"] == "ready"]
        existing = set((await db.scalars(select(MediaAsset.id).where(MediaAsset.id.in_(ids)))).all())
        for row in entries:
            if row.get("media_id") in existing:
                row.update(status="duplicate", reason="Identical image already in this project.")
                (directory / row["staged_name"]).unlink(missing_ok=True)
        job = MediaImportSession(id=job_id, project_id=project_id, entries=entries)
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
        pending.replace(path)
        with Image.open(path) as image:
            image.thumbnail((200, 200))
            image.convert("RGBA").save(thumbnail, format="PNG")
    finally:
        pending.unlink(missing_ok=True)
    return path, thumbnail


@router.post("/{session_id}/apply")
async def apply_import(project_id: str, session_id: str, db: Annotated[AsyncSession, Depends(get_db)]):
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
                except OSError:
                    row.update(status="skipped", reason="Could not place the image in workspace storage.")
                else:
                    db.add(MediaAsset(
                        id=row["media_id"], project_id=project_id, filename=row["filename"],
                        file_path=str(path), thumbnail_path=str(thumbnail), mime_type=row["mime_type"],
                        width=row["width"], height=row["height"], annotation_status="unannotated",
                    ))
                    row["status"] = "imported"
            committed.append(source)
        job.entries = entries
        await db.commit()
        for file in committed:
            try:
                file.unlink(missing_ok=True)
            except OSError:
                pass
        return _report(job)
    except Exception:
        await db.rollback()
        raise
