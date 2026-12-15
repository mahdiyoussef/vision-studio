"""Project data review and capture group repair."""

import asyncio
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import noload

from apps.backend.src.database.session import get_db
from apps.backend.src.shared.models import DatasetDoctorScan, DatasetVersion, MediaAsset, Project, ProjectClass
from apps.backend.src.shared.schemas import InputModel, ResourceId
from apps.backend.src.modules.datasets.application.dataset_doctor import dataset_findings
from apps.backend.src.modules.projects.application.project_classes import lock_project

router = APIRouter(prefix="/projects/{project_id}/dataset-doctor", tags=["Dataset Doctor"])
SCAN_BATCH_SIZE = 250


def _doctor_images(media):
    return [{
        "id": asset.id, "filename": asset.filename, "file_path": asset.file_path,
        "capture_group": asset.capture_group, "annotation_status": asset.annotation_status,
        "annotations": [item.project_class_id for item in asset.annotations],
    } for asset in media]


def _scan_report(scan):
    return {
        **scan.report,
        "scan": {
            "id": scan.id,
            "cursor": scan.cursor,
            "status": scan.status,
            "image_count": scan.image_count,
        },
    }


class GroupRepair(InputModel):
    a: ResourceId
    b: ResourceId
    group_a: str | None
    group_b: str | None


@router.get("")
async def doctor_report(project_id: str, db: AsyncSession = Depends(get_db)):
    if await db.scalar(select(Project.id).where(Project.id == project_id)) is None:
        raise HTTPException(404, "Project not found.")
    labels = dict((await db.execute(select(ProjectClass.id, ProjectClass.name)
                                   .where(ProjectClass.project_id == project_id).order_by(ProjectClass.name))).all())
    media = await db.scalars(select(MediaAsset).where(MediaAsset.project_id == project_id)
                            .options(noload(MediaAsset.project)).order_by(MediaAsset.id))
    images = [{
        "id": asset.id, "filename": asset.filename, "file_path": asset.file_path,
        "capture_group": asset.capture_group, "annotation_status": asset.annotation_status,
        "annotations": [item.project_class_id for item in asset.annotations],
    } for asset in media]
    version = await db.scalar(select(DatasetVersion).where(DatasetVersion.project_id == project_id)
                              .order_by(DatasetVersion.version.desc()).limit(1))
    findings = await asyncio.to_thread(dataset_findings, images, labels, version.manifest if version else None)
    return {
        **findings,
        "version": {"id": version.id, "number": version.version, "sha256": version.sha256,
                    "train_ratio": version.train_ratio, "holdout_ratio": version.holdout_ratio} if version else None,
    }


@router.post("/scan/step")
async def advance_doctor_scan(project_id: str, db: AsyncSession = Depends(get_db)):
    if await db.scalar(select(Project.id).where(Project.id == project_id)) is None:
        raise HTTPException(404, "Project not found.")
    labels = dict((await db.execute(select(ProjectClass.id, ProjectClass.name)
                                   .where(ProjectClass.project_id == project_id)
                                   .order_by(ProjectClass.name))).all())
    media = list(await db.scalars(
        select(MediaAsset).where(MediaAsset.project_id == project_id)
        .options(noload(MediaAsset.project)).order_by(MediaAsset.id)
    ))
    version = await db.scalar(
        select(DatasetVersion).where(DatasetVersion.project_id == project_id)
        .order_by(DatasetVersion.version.desc()).limit(1)
    )
    scan = await db.scalar(
        select(DatasetDoctorScan).where(DatasetDoctorScan.project_id == project_id)
        .order_by(DatasetDoctorScan.created_at.desc()).limit(1)
    )
    if scan is None:
        scan = DatasetDoctorScan(project_id=project_id)
        db.add(scan)
        await db.flush()
    elif scan.status == "completed" and scan.image_count == len(media):
        return _scan_report(scan)

    cursor = min(len(media), scan.cursor + SCAN_BATCH_SIZE)
    findings = await asyncio.to_thread(
        dataset_findings,
        _doctor_images(media[:cursor]),
        labels,
        version.manifest if version else None,
        cursor,
    )
    findings["image_count"] = len(media)
    scan.cursor = cursor
    scan.image_count = len(media)
    scan.status = "completed" if cursor == len(media) else "running"
    scan.report = findings
    await db.commit()
    return _scan_report(scan)


@router.post("/scan/reset")
async def reset_doctor_scan(project_id: str, db: AsyncSession = Depends(get_db)):
    if await db.scalar(select(Project.id).where(Project.id == project_id)) is None:
        raise HTTPException(404, "Project not found.")
    scans = list(await db.scalars(
        select(DatasetDoctorScan).where(DatasetDoctorScan.project_id == project_id)
    ))
    for scan in scans:
        await db.delete(scan)
    scan = DatasetDoctorScan(project_id=project_id)
    db.add(scan)
    await db.commit()
    return _scan_report(scan)


@router.post("/group")
async def group_images(project_id: str, selection: GroupRepair, db: AsyncSession = Depends(get_db)):
    if selection.a == selection.b:
        raise HTTPException(422, "Select two distinct images.")
    try:
        await lock_project(db, project_id)
        assets = list(await db.scalars(
            select(MediaAsset).where(MediaAsset.project_id == project_id)
            .options(noload(MediaAsset.project), noload(MediaAsset.annotations))
            .execution_options(populate_existing=True).order_by(MediaAsset.id).with_for_update(),
        ))
        by_id = {asset.id: asset for asset in assets}
        first, second = by_id.get(selection.a), by_id.get(selection.b)
        if first is None or second is None:
            raise HTTPException(404, "Select two images from this project.")
        if first.capture_group != selection.group_a or second.capture_group != selection.group_b:
            raise HTTPException(409, "These capture groups changed. Refresh the report before merging.")
        shared_group = first.capture_group or second.capture_group or f"review-{uuid4().hex[:12]}"
        previous = {group.casefold() for group in (first.capture_group, second.capture_group) if group}
        members = [asset for asset in assets if asset.id in {first.id, second.id}
                   or (asset.capture_group and asset.capture_group.casefold() in previous)]
        for asset in members:
            asset.capture_group = shared_group
        await db.commit()
        return {"capture_group": shared_group, "image_count": len(members)}
    except Exception:
        await db.rollback()
        raise
