import hashlib
import json

from fastapi import HTTPException
from apps.backend.src.shared.models import (
    Annotation,
    MediaAsset,
    Project,
    ProjectClass,
    ProjectClassRetirement,
)
from apps.backend.src.shared.schemas import ClassRetirementPlan
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import noload


async def lock_project(db: AsyncSession, project_id: str):
    change = await db.execute(
        update(Project).where(Project.id == project_id).values(updated_at=Project.updated_at),
    )
    if change.rowcount != 1:
        raise HTTPException(404, "Project not found.")


async def active_classes(db: AsyncSession, project_id: str, *, lock=False) -> dict[str, ProjectClass]:
    stmt = select(ProjectClass).where(ProjectClass.project_id == project_id).options(
        noload(ProjectClass.annotations), noload(ProjectClass.project),
    ).execution_options(populate_existing=True)
    if lock:
        stmt = stmt.with_for_update()
    return {row.id: row for row in await db.scalars(stmt)}


async def rename_class(db: AsyncSession, project_id: str, class_id: str, name: str):
    await lock_project(db, project_id)
    classes = await active_classes(db, project_id, lock=True)
    source = classes.get(class_id)
    if source is None:
        raise HTTPException(404, "Label not found in this project.")
    name = name.strip()
    if not name:
        raise HTTPException(422, "Enter a label name.")
    if any(row.id != class_id and row.name.casefold() == name.casefold() for row in classes.values()):
        raise HTTPException(409, "This project already has a label with that name.")
    source.name = name
    await db.commit()
    return source


async def plan_retirement(db: AsyncSession, project_id: str, source_id: str, destination_id: str | None, *, lock=False):
    classes = await active_classes(db, project_id, lock=lock)
    source = classes.get(source_id)
    if source is None:
        raise HTTPException(404, "Label not found in this project.")
    if len(classes) < 2:
        raise HTTPException(409, "Keep at least one active label in the project.")
    destination = classes.get(destination_id) if destination_id is not None else None
    if destination_id is not None and (destination is None or destination.id == source.id):
        raise HTTPException(422, "Choose another label from this project.")

    stmt = (
        select(Annotation.id, Annotation.media_id, Annotation.updated_at, MediaAsset.project_id)
        .outerjoin(MediaAsset, Annotation.media_id == MediaAsset.id)
        .where(Annotation.project_class_id == source.id)
        .order_by(Annotation.id)
    )
    if lock:
        stmt = stmt.with_for_update(of=Annotation)
    rows = (await db.execute(stmt)).all()
    if any(row.project_id != project_id for row in rows):
        raise HTTPException(409, "Repair annotation links that point outside this project before retiring the label.")
    if rows and destination is None:
        raise HTTPException(409, "Choose a replacement for this label's annotations.")

    payload = {
        "source": (source.id, source.name, source.color),
        "destination": (destination.id, destination.name, destination.color) if destination else None,
        "annotations": [(row.id, row.media_id, row.updated_at.isoformat()) for row in rows],
    }
    revision = hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()
    return ClassRetirementPlan(
        source_id=source.id, source_name=source.name,
        destination_id=destination.id if destination else None,
        destination_name=destination.name if destination else None,
        annotation_count=len(rows), image_count=len({row.media_id for row in rows}), revision=revision,
    )


async def apply_retirement(db: AsyncSession, project_id: str, source_id: str, destination_id: str | None, revision: str):
    await lock_project(db, project_id)
    plan = await plan_retirement(db, project_id, source_id, destination_id, lock=True)
    if revision != plan.revision:
        raise HTTPException(409, "Annotations or labels changed. Preview the impact again.")
    if plan.destination_id is not None:
        await db.execute(
            update(Annotation).where(Annotation.project_class_id == source_id)
            .values(project_class_id=plan.destination_id).execution_options(synchronize_session=False),
        )
    await db.execute(delete(ProjectClass).where(ProjectClass.id == source_id).execution_options(synchronize_session=False))
    db.add(ProjectClassRetirement(
        source_id=source_id, project_id=project_id, source_name=plan.source_name,
        destination_id=plan.destination_id, destination_name=plan.destination_name,
        annotation_count=plan.annotation_count,
    ))
    await db.commit()
    db.expire_all()
    return plan
