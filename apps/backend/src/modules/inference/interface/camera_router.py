import asyncio
import os
import uuid
from pathlib import Path
from typing import List

from apps.backend.src.database.session import get_db
from apps.backend.src.modules.media.application.image_ingestion import (
    normalize_image,
)
from apps.backend.src.modules.media.infrastructure.media_storage import (
    STORAGE_DIR,
)
from apps.backend.src.shared.models import (
    MediaAsset,
    Project,
)
from apps.backend.src.shared.schemas import (
    CameraCreate,
    CameraResponse,
    CameraSnapshotResponse,
)
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status,
)
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

router = APIRouter(tags=["Media & Annotations"])


@router.post("/projects/{project_id}/cameras", response_model=CameraResponse, status_code=status.HTTP_201_CREATED)
async def create_camera(
    project_id: str,
    body: CameraCreate,
    db: AsyncSession = Depends(get_db)
):
    """Registers an RTSP or HTTP camera stream for a project."""
    from apps.backend.src.modules.inference.infrastructure.camera_service import CameraService
    from apps.backend.src.shared.models import CameraRecord

    if not CameraService.validate_stream_url(body.rtsp_url):
        raise HTTPException(status_code=400, detail="Enter a stream URL with a host and an RTSP, RTSPS, HTTP, or HTTPS scheme.")

    p_stmt = select(Project).where(Project.id == project_id)
    if not (await db.execute(p_stmt)).scalars().first():
        raise HTTPException(status_code=404, detail="Project not found")

    pwd_hash = CameraService.encrypt_credential(body.password) if body.password else None
    camera = CameraRecord(
        project_id=project_id,
        name=body.name,
        rtsp_url=body.rtsp_url,
        username_enc=body.username,
        password_enc=pwd_hash,
    )
    db.add(camera)
    await db.commit()
    await db.refresh(camera)

    return CameraResponse(
        id=camera.id,
        project_id=camera.project_id,
        name=camera.name,
        rtsp_url=camera.rtsp_url,
        has_credentials=bool(camera.password_enc or camera.username_enc),
        last_snapshot_at=camera.last_snapshot_at,
        created_at=camera.created_at,
    )


@router.get("/projects/{project_id}/cameras", response_model=List[CameraResponse])
async def list_cameras(project_id: str, db: AsyncSession = Depends(get_db)):
    """Lists all IP/RTSP cameras configured for a project."""
    from apps.backend.src.shared.models import CameraRecord
    stmt = select(CameraRecord).where(CameraRecord.project_id == project_id)
    cameras = (await db.execute(stmt)).scalars().all()
    return [
        CameraResponse(
            id=c.id,
            project_id=c.project_id,
            name=c.name,
            rtsp_url=c.rtsp_url,
            has_credentials=bool(c.password_enc or c.username_enc),
            last_snapshot_at=c.last_snapshot_at,
            created_at=c.created_at,
        )
        for c in cameras
    ]


@router.get("/projects/{project_id}/cameras/diagnostics")
async def get_camera_fleet_diagnostics(project_id: str, db: AsyncSession = Depends(get_db)):
    """Return credential-safe diagnostics for all configured cameras in a project."""
    from apps.backend.src.modules.inference.infrastructure.camera_service import CameraService
    from apps.backend.src.shared.models import CameraRecord

    if await db.get(Project, project_id) is None:
        raise HTTPException(404, "Project not found")
    cameras = (await db.execute(select(CameraRecord).where(CameraRecord.project_id == project_id))).scalars().all()
    items = [
        CameraService.diagnose_camera(c.id, c.name, c.rtsp_url, c.last_snapshot_at)
        for c in cameras
    ]
    return {
        "project_id": project_id,
        "total_cameras": len(items),
        "ready_count": sum(1 for item in items if item["status"] == "ready"),
        "cameras": items,
    }


@router.post("/cameras/{camera_id}/snapshot", response_model=CameraSnapshotResponse)
async def grab_camera_snapshot(
    camera_id: str,
    db: AsyncSession = Depends(get_db)
):
    """Grabs a single live frame from an RTSP camera and ingests it into the project media assets."""
    from datetime import datetime, timezone

    from apps.backend.src.modules.inference.application.inference_sources import SourceUnavailable
    from apps.backend.src.modules.inference.infrastructure.camera_service import CameraService
    from apps.backend.src.shared.models import CameraRecord

    stmt = select(CameraRecord).where(CameraRecord.id == camera_id)
    camera = (await db.execute(stmt)).scalars().first()
    if not camera:
        raise HTTPException(status_code=404, detail="Camera not found")
    if not CameraService.validate_stream_url(camera.rtsp_url):
        raise HTTPException(422, "The saved camera stream URL is invalid.")

    project_storage = os.path.join(STORAGE_DIR, camera.project_id)
    os.makedirs(project_storage, exist_ok=True)
    snapshot_filename = f"snapshot_{camera.id}_{uuid.uuid4().hex[:8]}.jpg"
    snapshot_path = Path(project_storage) / snapshot_filename
    try:
        try:
            await asyncio.to_thread(CameraService.capture_snapshot, camera.rtsp_url, snapshot_path)
        except SourceUnavailable as error:
            raise HTTPException(503, "Could not capture a frame. Check that the camera is online and the stream URL is correct.") from error
        try:
            width, height, _, _, _ = await asyncio.to_thread(normalize_image, snapshot_path)
        except (OSError, ValueError, Image.DecompressionBombError) as error:
            raise HTTPException(502, "The camera returned an unreadable snapshot.") from error

        media_asset = MediaAsset(
            project_id=camera.project_id,
            filename=snapshot_filename,
            file_path=str(snapshot_path),
            thumbnail_path=None,
            mime_type="image/jpeg",
            width=width,
            height=height,
            annotation_status="unannotated",
        )
        db.add(media_asset)
        camera.last_snapshot_at = datetime.now(timezone.utc)
        await db.commit()
    except Exception:
        await db.rollback()
        snapshot_path.unlink(missing_ok=True)
        raise
    await db.refresh(media_asset)

    return CameraSnapshotResponse(
        camera_id=camera.id,
        media_id=media_asset.id,
        snapshot_path=str(snapshot_path),
        width=width,
        height=height,
    )
