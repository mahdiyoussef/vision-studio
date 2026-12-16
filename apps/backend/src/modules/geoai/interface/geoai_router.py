import asyncio
import base64
import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated
from uuid import NAMESPACE_URL, uuid4, uuid5

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.backend.src.database.session import get_db
from apps.backend.src.config.settings import settings
from apps.backend.src.shared.models import MediaAsset, MediaGeoReference, Project
from apps.backend.src.shared.schemas import InputModel
from apps.backend.src.modules.media.application.image_ingestion import MAX_IMAGE_BYTES, UploadTooLarge, copy_upload, file_checksum
from apps.backend.src.modules.projects.application.project_classes import lock_project
from apps.backend.src.modules.geoai.infrastructure.raster_georeference import RasterUnavailable, prepare_raster
from apps.backend.src.modules.geoai.infrastructure.stac_catalog import CatalogError, StacCatalog
from apps.backend.src.modules.media.infrastructure.media_storage import STORAGE_DIR, generate_thumbnail

router = APIRouter(prefix="/projects/{project_id}/geo", tags=["GeoAI"])
RASTER_TASKS = asyncio.Semaphore(2)
StacId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,199}$")]
DateText = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]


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
    source_metadata: dict | None = None


def validate_bounds(bounds: GeoBounds):
    if bounds.west >= bounds.east:
        raise HTTPException(422, "West must be less than east. Use bounds that do not cross the antimeridian.")
    if bounds.south >= bounds.north:
        raise HTTPException(422, "South must be less than north.")


@router.get("", response_model=list[GeoReferenceResponse], response_model_exclude_none=True)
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


@router.put("/media/{media_id}", response_model=GeoReferenceResponse, response_model_exclude_none=True)
async def set_georeference(project_id: str, media_id: str, bounds: GeoBounds, db: AsyncSession = Depends(get_db)):
    validate_bounds(bounds)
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


def _read_raster(file, world_bytes, epsg, preview):
    with TemporaryDirectory(prefix="visionstudio-raster-") as directory:
        source = Path(directory, "source")
        copy_upload(file, source, MAX_IMAGE_BYTES)
        raster = prepare_raster(source, world_bytes, epsg, max_edge=600 if preview else 2048)
        raster.metadata["sha256"] = file_checksum(source)
        return raster


def _place_raster(storage, thumbnail, image):
    storage.parent.mkdir(parents=True, exist_ok=True)
    thumbnail.parent.mkdir(parents=True, exist_ok=True)
    staging = storage.with_suffix(".staging")
    try:
        staging.write_bytes(image)
        generate_thumbnail(str(staging), str(thumbnail))
        staging.replace(storage)
    except Exception:
        thumbnail.unlink(missing_ok=True)
        raise
    finally:
        staging.unlink(missing_ok=True)


@router.post("/raster")
async def import_raster(
    project_id: str,
    file: Annotated[UploadFile, File()],
    db: Annotated[AsyncSession, Depends(get_db)],
    world_file: Annotated[UploadFile | None, File()] = None,
    epsg: Annotated[str | None, Form(max_length=32)] = None,
    preview: bool = True,
):
    if await db.scalar(select(Project.id).where(Project.id == project_id)) is None:
        raise HTTPException(404, "Project not found.")
    world_bytes = await world_file.read(4097) if world_file is not None else None
    if world_bytes is not None and len(world_bytes) > 4096:
        raise HTTPException(422, "Use a world file smaller than 4 KiB.")
    try:
        async with RASTER_TASKS:
            raster = await asyncio.to_thread(_read_raster, file.file, world_bytes, epsg, preview)
    except UploadTooLarge:
        raise HTTPException(413, "Raster uploads are limited to 64 MiB.") from None
    except RasterUnavailable as error:
        raise HTTPException(503, str(error)) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    except OSError as error:
        raise HTTPException(503, "Raster staging storage is unavailable.") from error
    if preview:
        return _raster_preview(raster)

    key = json.dumps([project_id, raster.metadata["sha256"], raster.metadata["crs"], raster.metadata["affine"]])
    filename = Path((file.filename or "raster").replace("\\", "/")).stem
    filename = "".join(char for char in filename if ord(char) >= 32)[:180] or "raster"
    return await _publish_raster(project_id, filename, key, raster, db)


def _raster_preview(raster):
    return {
        "bounds": raster.bounds, "metadata": raster.metadata,
        "preview_png": base64.b64encode(raster.png).decode("ascii"),
    }


async def _publish_raster(project_id, filename, key, raster, db):
    media_id = str(uuid5(NAMESPACE_URL, f"visionstudio/raster/{key}"))
    storage = Path(STORAGE_DIR, project_id, f"{media_id}.png")
    thumbnail = Path(STORAGE_DIR, "thumbnails", project_id, f"{media_id}.png")
    published = False
    try:
        await lock_project(db, project_id)
        if await db.get(MediaAsset, media_id) is None:
            from datetime import datetime, timezone

            await asyncio.to_thread(_place_raster, storage, thumbnail, raster.png)
            published = True
            meta = raster.metadata or {}
            source_lineage = {
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
                "source_sha256": meta.get("sha256"),
                "crs": meta.get("crs"),
                "bands": meta.get("bands"),
                "license": meta.get("license"),
                "stac_collection": meta.get("collection"),
                "stac_item": meta.get("item_id"),
                "stac_asset": meta.get("asset"),
                "query_window": raster.bounds,
            }
            db.add(MediaAsset(
                id=media_id, project_id=project_id, filename=f"{filename}.png", file_path=str(storage),
                thumbnail_path=str(thumbnail), mime_type="image/png", width=raster.width, height=raster.height,
                source_lineage=source_lineage,
            ))
            await db.flush()
        reference = await db.get(MediaGeoReference, media_id)
        if reference is None:
            reference = MediaGeoReference(media_id=media_id, **raster.bounds, source_metadata=raster.metadata)
            db.add(reference)
        await db.commit()
    except Exception as error:
        try:
            if published:
                storage.unlink(missing_ok=True)
                thumbnail.unlink(missing_ok=True)
        finally:
            await db.rollback()
        if isinstance(error, OSError):
            raise HTTPException(503, "Could not save the reprojected image in workspace storage.") from error
        raise
    return {"media_id": media_id}


class StacSearch(InputModel):
    collection: StacId
    bounds: GeoBounds
    start: DateText
    end: DateText
    max_cloud: float = Field(default=100, ge=0, le=100)


class StacSelection(InputModel):
    collection: StacId
    item_id: StacId
    asset: StacId
    bounds: GeoBounds


def _catalog():
    return StacCatalog(settings.STAC_CATALOG_URL, settings.STAC_ASSET_HOSTS)


async def _require_project(db, project_id):
    if await db.scalar(select(Project.id).where(Project.id == project_id)) is None:
        raise HTTPException(404, "Project not found.")


@router.post("/stac/search")
async def search_stac(project_id: str, request: StacSearch, db: AsyncSession = Depends(get_db)):
    await _require_project(db, project_id)
    validate_bounds(request.bounds)
    try:
        start, end = date.fromisoformat(request.start), date.fromisoformat(request.end)
        if start > end:
            raise ValueError
    except ValueError:
        raise HTTPException(422, "Enter a valid start date on or before the end date.") from None
    extent = [request.bounds.west, request.bounds.south, request.bounds.east, request.bounds.north]
    period = f"{start}T00:00:00Z/{end}T23:59:59Z"
    try:
        def search():
            return _catalog().search(request.collection, extent, period, request.max_cloud)

        return await asyncio.to_thread(search)
    except CatalogError as error:
        raise HTTPException(502, str(error)) from error


def _read_stac_raster(selection: StacSelection, preview: bool):
    catalog = _catalog()
    raw, item = catalog.get_item(selection.collection, selection.item_id)
    if all(asset["key"] != selection.asset for asset in item["assets"]):
        raise ValueError("Choose a cloud-optimized image asset from the configured catalog.")
    url = raw["assets"][selection.asset]["href"]
    filename = Path(f"{uuid4().hex}.tif")

    def open_range(path, mode="rb"):
        if Path(path).name != filename.name:
            raise FileNotFoundError(path)
        if mode not in {"r", "rb"}:
            raise OSError("Cloud rasters are read-only.")
        return catalog.create_reader(url)

    raster = prepare_raster(filename, None, None, 600 if preview else 2048,
                            opener=open_range, clip=selection.bounds.model_dump())
    raster.metadata.update(
        sha256=hashlib.sha256(raster.png).hexdigest(),
        stac={
            "catalog": catalog.base, "collection": selection.collection, "item_id": selection.item_id,
            "asset": selection.asset, "license": item["license"], "footprint": item["footprint"],
            "datetime": item["datetime"], "retrieved_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    return raster


@router.post("/stac/raster")
async def import_stac_raster(project_id: str, selection: StacSelection, preview: bool = True, db: AsyncSession = Depends(get_db)):
    await _require_project(db, project_id)
    validate_bounds(selection.bounds)
    try:
        async with RASTER_TASKS:
            raster = await asyncio.to_thread(_read_stac_raster, selection, preview)
    except CatalogError as error:
        raise HTTPException(502, str(error)) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    except RasterUnavailable as error:
        raise HTTPException(503, str(error)) from error
    if preview:
        return _raster_preview(raster)
    key = json.dumps([project_id, selection.collection, selection.item_id, selection.asset, raster.bounds, raster.metadata["sha256"]])
    return await _publish_raster(project_id, selection.item_id[:160], key, raster, db)


def validate_spatial_splits(items: list[dict], buffer_deg: float = 0.0) -> dict:
    """Detect spatial overlap (with optional buffer in degrees) across different dataset splits."""
    overlapping_pairs = []
    site_folds: dict[str, set[str]] = {}
    for item in items:
        site = item.get("capture_group") or item.get("site") or "unassigned"
        site_folds.setdefault(site, set()).add(item["split"])

    for i in range(len(items)):
        a = items[i]
        for j in range(i + 1, len(items)):
            b = items[j]
            if a["split"] == b["split"]:
                continue
            # Check bounding box overlap with buffer_deg expansion
            if (
                a["east"] + buffer_deg > b["west"]
                and b["east"] + buffer_deg > a["west"]
                and a["north"] + buffer_deg > b["south"]
                and b["north"] + buffer_deg > a["south"]
            ):
                overlapping_pairs.append({
                    "media_a": a["media_id"],
                    "split_a": a["split"],
                    "media_b": b["media_id"],
                    "split_b": b["split"],
                    "buffer_deg": buffer_deg,
                })

    cross_split_sites = sorted(site for site, splits in site_folds.items() if site != "unassigned" and len(splits) > 1)
    return {
        "checked_items": len(items),
        "buffer_deg": buffer_deg,
        "has_spatial_leakage": bool(overlapping_pairs or cross_split_sites),
        "overlapping_pairs": overlapping_pairs,
        "cross_split_sites": cross_split_sites,
    }


@router.get("/spatial-split-audit")
async def audit_spatial_splits(
    project_id: str,
    buffer_deg: float = 0.0,
    db: AsyncSession = Depends(get_db),
):
    """Audit georeferenced media splits for spatial overlap or cross-split site leakage."""
    from apps.backend.src.shared.models import DatasetVersion

    await _require_project(db, project_id)
    if buffer_deg < 0 or buffer_deg > 10:
        raise HTTPException(422, "buffer_deg must be between 0 and 10 degrees.")

    latest_version = (
        await db.execute(
            select(DatasetVersion)
            .where(DatasetVersion.project_id == project_id)
            .order_by(DatasetVersion.version.desc())
            .limit(1)
        )
    ).scalars().first()
    split_by_media: dict[str, str] = {}
    if latest_version and isinstance(latest_version.manifest, dict):
        for img in latest_version.manifest.get("images", []):
            mid = img.get("media_id")
            if mid and img.get("split"):
                split_by_media[str(mid)] = str(img["split"])

    rows = (
        await db.execute(
            select(MediaAsset, MediaGeoReference)
            .join(MediaGeoReference, MediaGeoReference.media_id == MediaAsset.id)
            .where(MediaAsset.project_id == project_id)
            .order_by(MediaAsset.id)
        )
    ).all()
    items = [
        {
            "media_id": asset.id,
            "split": split_by_media.get(asset.id, "train"),
            "capture_group": asset.capture_group,
            "south": geo.south,
            "west": geo.west,
            "north": geo.north,
            "east": geo.east,
        }
        for asset, geo in rows
    ]
    return validate_spatial_splits(items, buffer_deg=buffer_deg)
