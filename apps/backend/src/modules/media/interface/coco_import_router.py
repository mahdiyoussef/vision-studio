import asyncio
import json
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import noload

from apps.backend.src.database.session import get_db
from apps.backend.src.shared.models import Annotation, MediaAsset, Project
from apps.backend.src.modules.media.application.coco_import import MAX_DOCUMENT_BYTES, parse_coco, plan_coco, plan_revision
from apps.backend.src.modules.projects.application.project_classes import active_classes, lock_project

router = APIRouter(prefix="/projects/{project_id}/annotation-imports/coco", tags=["Dataset annotation import"])


@router.post("/{action}")
async def coco_import(
    project_id: str, action: Literal["preview", "apply"], file: Annotated[UploadFile, File()],
    db: Annotated[AsyncSession, Depends(get_db)],
    mapping: Annotated[str, Form()] = "{}", revision: Annotated[str | None, Form()] = None,
):
    if action == "apply" and not revision:
        raise HTTPException(422, "Preview the COCO import before applying it.")
    applying = action == "apply"
    content = await file.read(MAX_DOCUMENT_BYTES + 1)
    if len(content) > MAX_DOCUMENT_BYTES:
        raise HTTPException(413, "Choose a COCO JSON file under 16 MiB.")
    try:
        document = await asyncio.to_thread(parse_coco, content)
        destinations = json.loads(mapping)
        if not isinstance(destinations, dict) or any(value is not None and not isinstance(value, str) for value in destinations.values()):
            raise ValueError("Map each COCO category to a project label ID or skip it.")
    except (ValueError, RecursionError) as exc:
        raise HTTPException(422, str(exc)) from exc

    try:
        if applying:
            await lock_project(db, project_id)
        elif await db.scalar(select(Project.id).where(Project.id == project_id)) is None:
            raise HTTPException(404, "Project not found.")
        classes = await active_classes(db, project_id, lock=applying)
        names = {key: row.name for key, row in classes.items()}
        stmt = (
            select(MediaAsset).where(MediaAsset.project_id == project_id).order_by(MediaAsset.id)
            .options(noload(MediaAsset.project)).execution_options(populate_existing=True)
        )
        if applying:
            stmt = stmt.with_for_update()
        images = (await db.scalars(stmt)).all()
        try:
            report, planned, revisions = plan_coco(document, images, names, destinations)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        token = plan_revision(content, report, revisions, names)
        if not applying:
            return {**report, "revision": token}
        if revision != token:
            raise HTTPException(409, "The file, label mappings or saved annotations changed. Preview the import again.")
        for asset, fields in planned:
            db.add(Annotation(media_id=asset.id, **fields))
            asset.annotation_status = "completed"
        await db.commit()
        return {**report, "imported": len(planned)}
    except Exception:
        await db.rollback()
        raise
