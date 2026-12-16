from typing import List

from apps.backend.src.database.session import get_db
from apps.backend.src.shared.models import (
    ModelVersion,
)
from apps.backend.src.shared.schemas import (
    EdgeExportRequest,
    EdgeExportResponse,
    EdgePresetResponse,
)
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

router = APIRouter(tags=["Model Registry"])


@router.get("/models/edge-presets", response_model=List[EdgePresetResponse])
async def list_edge_presets():
    """Returns available target hardware presets (Jetson Orin, Coral TPU, OpenVINO, ONNX)."""
    from apps.backend.src.modules.mlops.application.edge_export_service import EdgeExportService
    presets = EdgeExportService.list_presets()
    return [
        EdgePresetResponse(
            preset_id=p["preset_id"],
            target_name=p["target_name"],
            format=p["format"],
            device=p["device"],
            runtime=p["runtime"],
            package=p["package"],
        )
        for p in presets
    ]


@router.post("/models/{model_id}/export/edge", response_model=EdgeExportResponse)
async def export_model_for_edge(
    model_id: str,
    body: EdgeExportRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Packages a model for a specific edge accelerator with optimized config,
    tailored infer_sample.py, and target deployment instructions.
    """
    from apps.backend.src.modules.mlops.application.edge_export_service import EdgeExportService

    model = (await db.execute(select(ModelVersion).where(ModelVersion.id == model_id))).scalars().first()
    model_name = f"model_v{model.version}" if model else f"model_{model_id[:8]}"

    bundle = EdgeExportService.package_edge_bundle(
        preset_id=body.target_preset,
        model_id=model_id,
        model_name=model_name,
    )
    return EdgeExportResponse(**bundle)
