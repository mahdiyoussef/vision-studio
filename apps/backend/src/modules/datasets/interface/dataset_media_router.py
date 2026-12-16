import os
import uuid

from apps.backend.src.database.session import get_db
from apps.backend.src.modules.datasets.application.export_service import (
    export_coco,
    export_yolo_zip,
)
from apps.backend.src.modules.media.infrastructure.media_storage import STORAGE_DIR
from apps.backend.src.shared.models import (
    MediaAsset,
    Project,
)
from apps.backend.src.shared.schemas import (
    ExportRequest,
    SyntheticBatchCreate,
    SyntheticBatchResponse,
)
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status,
)
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

router = APIRouter(tags=["Media & Annotations"])
synthetic_router = APIRouter(tags=["Media & Annotations"])


@router.post("/projects/{project_id}/export")
async def export_dataset(
    project_id: str,
    req: ExportRequest,
    db: AsyncSession = Depends(get_db)
):
    if req.format == "coco":
        data = await export_coco(project_id, req.train_ratio, db)
        return data
    elif req.format == "yolo":
        zip_path = await export_yolo_zip(project_id, req.train_ratio, db)
        return FileResponse(
            zip_path,
            media_type="application/zip",
            filename=f"project_{project_id}_YOLO.zip"
        )
    else:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported export format")


@synthetic_router.post("/projects/{project_id}/synthetic-batches", response_model=SyntheticBatchResponse, status_code=status.HTTP_201_CREATED)
async def generate_synthetic_batch(
    project_id: str,
    body: SyntheticBatchCreate,
    db: AsyncSession = Depends(get_db)
):
    """
    Generates synthetic training images via Poisson blending and object compositing,
    automatically generating valid ground-truth bounding box annotations.
    """
    from apps.backend.src.modules.datasets.application.synthetic_data_service import (
        SyntheticDataService,
    )

    proj = (await db.execute(select(Project).where(Project.id == project_id))).scalars().first()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")

    out_dir = os.path.join(STORAGE_DIR, project_id, "synthetic")
    svc = SyntheticDataService()
    samples = svc.generate_synthetic_batch(output_dir=out_dir, count=body.count)

    # Ingest synthetic samples to project media assets
    batch_id = str(uuid.uuid4())
    for s in samples:
        asset = MediaAsset(
            project_id=project_id,
            filename=s["filename"],
            file_path=s["file_path"],
            thumbnail_path=None,
            mime_type="image/png" if s["filename"].endswith(".png") else "image/jpeg",
            width=s["width"],
            height=s["height"],
            annotation_status="unannotated",
            source_lineage=s.get("provenance"),
        )
        db.add(asset)

    await db.commit()

    return SyntheticBatchResponse(
        batch_id=batch_id,
        count=len(samples),
        samples=samples,
    )
