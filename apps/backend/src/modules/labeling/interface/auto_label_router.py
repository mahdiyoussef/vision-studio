import asyncio
from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload

from apps.backend.src.database.session import get_db
from apps.backend.src.shared.models import MediaAsset, Project, ProjectClass, Annotation
from apps.backend.src.shared.schemas import AnnotationResponse, AutoLabelRequest, SmartMaskRequest
from apps.backend.src.modules.labeling.application.auto_label_service import propose_boxes, smart_mask_box
from apps.backend.src.modules.training.infrastructure.ml_execution import MLUnavailable

router = APIRouter(tags=["Auto-Label"])


def _default_class(project_classes) -> object:
    if not project_classes:
        raise HTTPException(status_code=400, detail="Project has no classes")
    return project_classes[0]


@router.post("/media/{media_id}/auto-label", response_model=List[AnnotationResponse])
async def auto_label_media(media_id: str, body: AutoLabelRequest, db: AsyncSession = Depends(get_db), persist: bool = False):
    stmt = select(MediaAsset).where(MediaAsset.id == media_id).options(selectinload(MediaAsset.annotations))
    media = (await db.execute(stmt)).scalars().first()
    if not media:
        raise HTTPException(status_code=404, detail="Media asset not found")
    proj_stmt = select(Project).where(Project.id == media.project_id).options(selectinload(Project.classes))
    project = (await db.execute(proj_stmt)).scalars().first()
    target = None
    if body.target_class_id:
        target = next((c for c in project.classes if c.id == body.target_class_id), None)
        if not target:
            raise HTTPException(status_code=404, detail="Target class not found")
    else:
        target = _default_class(project.classes)

    try:
        boxes = await asyncio.to_thread(propose_boxes, media.file_path, media.width or 640, media.height or 480, body.confidence)
    except MLUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    # Filter by requested confidence
    boxes = [b for b in boxes if b["confidence"] >= body.confidence]

    results = []
    for b in boxes:
        bbox = {"x": b["x"], "y": b["y"], "w": b["w"], "h": b["h"]}
        results.append(Annotation(
            media_id=media_id,
            project_class_id=target.id,
            annotation_type="box",
            coordinates=dict(bbox),
            bbox=dict(bbox),
            area=float(b["w"] * b["h"]),
            is_model_generated=True,
        ))
    if persist:
        for r in results:
            db.add(r)
        media.annotation_status = "in_progress" if results else media.annotation_status
        await db.commit()
        for r in results:
            await db.refresh(r)
        return results
    # Dry-run: return unsaved preview payloads (transient ids omitted -> use empty response shape)
    # To keep AnnotationResponse contract, we return ORM-less dicts via manual construction.
    out = []
    for r in results:
        out.append(AnnotationResponse(
            id=f"preview-{media_id}-{int(r.bbox['x'])}-{int(r.bbox['y'])}",
            media_id=media_id,
            project_class_id=r.project_class_id,
            annotation_type="box",
            coordinates=r.coordinates,
            bbox=r.bbox,
            area=r.area,
            is_model_generated=True,
            created_at=media.created_at,
            updated_at=media.created_at,
        ))
    return out


@router.post("/media/{media_id}/auto-label/apply", response_model=List[AnnotationResponse])
async def apply_auto_label(media_id: str, body: AutoLabelRequest, db: AsyncSession = Depends(get_db)):
    return await auto_label_media(media_id, body, db, persist=True)


@router.post("/media/smart-mask", response_model=AnnotationResponse)
async def smart_mask_click(body: SmartMaskRequest, db: AsyncSession = Depends(get_db)):
    media = (await db.execute(select(MediaAsset).where(MediaAsset.id == body.media_id))).scalars().first()
    if not media:
        raise HTTPException(status_code=404, detail="Media asset not found")
    cls = (await db.execute(select(ProjectClass).where(ProjectClass.id == body.target_class_id))).scalars().first()
    if not cls or cls.project_id != media.project_id:
        raise HTTPException(status_code=404, detail="Class not found")
    box = smart_mask_box(body.click_x, body.click_y, media.width or 640, media.height or 480, body.box_size)
    ann = Annotation(
        media_id=media.id,
        project_class_id=cls.id,
        annotation_type="box",
        coordinates=dict(box),
        bbox=dict(box),
        area=float(box["w"] * box["h"]),
        is_model_generated=True,
    )
    db.add(ann)
    media.annotation_status = "completed"
    await db.commit()
    await db.refresh(ann)
    return ann
