from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from services.api.database import get_db
from services.api.models import MediaAsset, MediaGeoReference, Project
from services.api.schemas import InputModel
from services.api.services.project_classes import lock_project

router = APIRouter(prefix="/projects/{project_id}/geo", tags=["GeoAI"])


class GeoBounds(InputModel):
    west: float = Field(ge=-180, le=180)
    south: float = Field(ge=-90, le=90)
    east: float = Field(ge=-180, le=180)
    north: float = Field(ge=-90, le=90)

class GeoReferenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    media_id: str
    west: float
    south: float
    east: float
    north: float


@router.get("", response_model=list[GeoReferenceResponse])
async def list_georeferences(project_id: str, db: AsyncSession = Depends(get_db)):
    if await db.scalar(select(Project.id).where(Project.id == project_id)) is None:
        raise HTTPException(404, "Project not found.")
    query = (
        select(MediaGeoReference)
        .join(MediaAsset, MediaAsset.id == MediaGeoReference.media_id)
        .where(MediaAsset.project_id == project_id)
        .order_by(MediaGeoReference.media_id)
    )
    return list(await db.scalars(query))


async def lock_media(db: AsyncSession, project_id: str, media_id: str):
    await lock_project(db, project_id)
    result = await db.execute(
        select(MediaAsset.width, MediaAsset.height)
        .where(MediaAsset.id == media_id, MediaAsset.project_id == project_id)
        .with_for_update()
    )
    media = result.one_or_none()
    if media is None:
        raise HTTPException(404, "Image not found in this project.")
    return media


@router.put("/media/{media_id}", response_model=GeoReferenceResponse)
async def set_georeference(project_id: str, media_id: str, bounds: GeoBounds, db: AsyncSession = Depends(get_db)):
    if bounds.west >= bounds.east:
        raise HTTPException(422, "West must be less than east. Use bounds that do not cross the antimeridian.")
    if bounds.south >= bounds.north:
        raise HTTPException(422, "South must be less than north.")
    width, height = await lock_media(db, project_id, media_id)
    if not width or not height:
        raise HTTPException(422, "Import a decoded image with pixel dimensions before placing it on the map.")
    reference = await db.get(MediaGeoReference, media_id)
    if reference is None:
        reference = MediaGeoReference(media_id=media_id, **bounds.model_dump())
        db.add(reference)
    else:
        reference.west = bounds.west
        reference.south = bounds.south
        reference.east = bounds.east
        reference.north = bounds.north
    await db.commit()
    return reference


@router.delete("/media/{media_id}", status_code=204)
async def remove_georeference(project_id: str, media_id: str, db: AsyncSession = Depends(get_db)):
    await lock_media(db, project_id, media_id)
    await db.execute(delete(MediaGeoReference).where(MediaGeoReference.media_id == media_id))
    await db.commit()
    return Response(status_code=204)
