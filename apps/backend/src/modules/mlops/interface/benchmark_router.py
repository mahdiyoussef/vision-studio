from typing import List

from apps.backend.src.database.session import get_db
from apps.backend.src.shared.models import (
    EnsembleRecord,
    MediaAsset,
)
from apps.backend.src.shared.schemas import (
    ExplainRequest,
    ExplainResponse,
    InferenceDetection,
    InferenceImageResponse,
)
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

router = APIRouter(tags=["Model Registry"])


@router.post("/ensembles/{ensemble_id}/infer/media/{media_id}", response_model=InferenceImageResponse)
async def infer_ensemble(ensemble_id: str, media_id: str, db: AsyncSession = Depends(get_db)):
    """Runs inference across all ensemble models and applies Weighted Box Fusion (WBF) (F7)."""
    import time

    from apps.backend.src.modules.inference.application.prediction_service import predict
    from apps.backend.src.modules.inference.infrastructure.checkpoint_catalog import (
        project_class_map,
        resolve_checkpoint,
    )
    from apps.backend.src.modules.mlops.application.ensemble_service import weighted_box_fusion

    ens = (await db.execute(select(EnsembleRecord).where(EnsembleRecord.id == ensemble_id))).scalars().first()
    if not ens:
        raise HTTPException(status_code=404, detail="Ensemble not found")

    media = (await db.execute(select(MediaAsset).where(MediaAsset.id == media_id))).scalars().first()
    if not media or media.project_id != ens.project_id:
        raise HTTPException(status_code=404, detail="Media not found in the ensemble project")

    start_t = time.perf_counter()
    cmap, default_id = await project_class_map(ens.project_id, db)

    model_preds: List[List[dict]] = []
    for mv_id in ens.model_version_ids:
        ckpt, _, _, _ = await resolve_checkpoint(ens.project_id, mv_id, None, db)
        dets, _ = await predict(media.file_path, ckpt, cmap, default_id)
        model_preds.append(dets)

    # Weighted Box Fusion across all model detection sets
    fused_dets = weighted_box_fusion(
        model_predictions=model_preds,
        weights=ens.weights,
        iou_threshold=ens.iou_threshold,
    )
    total_latency = (time.perf_counter() - start_t) * 1000.0

    return InferenceImageResponse(
        detections=[InferenceDetection(**d) for d in fused_dets],
        latency_ms=round(total_latency, 1),
        model_version_id=None,
    )


# --- F5: Grad-CAM / Saliency Map Explainability ---

@router.post("/models/{model_id}/explain", response_model=ExplainResponse)
async def explain_model_prediction(
    model_id: str,
    body: ExplainRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Computes a local Gradient-CAM / Saliency feature attribution heatmap for an image.
    Provides visual verification of what spatial features influenced the model prediction.
    """
    from apps.backend.src.modules.mlops.application.saliency_service import GradCAMService

    # Resolve image path
    image_path = "storage/sample.jpg"
    if body.image_id:
        media = (await db.execute(select(MediaAsset).where(MediaAsset.id == body.image_id))).scalars().first()
        if media:
            image_path = media.file_path

    service = GradCAMService(target_layer=body.layer or "backbone.cv3")
    result = service.compute_saliency(
        image_path=image_path,
        target_class=body.target_class,
        layer=body.layer,
    )
    return ExplainResponse(**result)
