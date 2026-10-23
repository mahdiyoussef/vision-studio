import os
from typing import List
import numpy as np
from PIL import Image
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from services.api.database import get_db
from services.api.models import Project, MediaAsset, Annotation, AugmentationRecipe
from services.api.schemas import (
    AugmentationRecipeCreate,
    AugmentationRecipeResponse,
    AugmentationPreviewRequest,
    AugmentationPreviewResponse,
    TransformedAnnotation,
    TransformStepSpec,
)
from services.api.services.augmentation_service import (
    apply_augmentation_to_image,
    create_sample_preview_image,
    image_to_base64,
)

router = APIRouter(tags=["Augmentation & Filters"])


@router.post("/projects/{project_id}/augmentation-recipes", response_model=AugmentationRecipeResponse, status_code=status.HTTP_201_CREATED)
async def create_augmentation_recipe(
    project_id: str,
    recipe_in: AugmentationRecipeCreate,
    db: AsyncSession = Depends(get_db)
):
    stmt = select(Project).where(Project.id == project_id)
    result = await db.execute(stmt)
    project = result.scalars().first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    recipe = AugmentationRecipe(
        project_id=project_id,
        name=recipe_in.name,
        version=1,
        pipeline_spec=[step.model_dump() for step in recipe_in.pipeline_spec]
    )
    db.add(recipe)
    await db.commit()
    await db.refresh(recipe)

    return AugmentationRecipeResponse(
        id=recipe.id,
        project_id=recipe.project_id,
        name=recipe.name,
        version=recipe.version,
        pipeline_spec=[TransformStepSpec(**step) for step in recipe.pipeline_spec],
        created_at=recipe.created_at,
        updated_at=recipe.updated_at
    )


@router.get("/projects/{project_id}/augmentation-recipes", response_model=List[AugmentationRecipeResponse])
async def list_augmentation_recipes(project_id: str, db: AsyncSession = Depends(get_db)):
    stmt = select(AugmentationRecipe).where(AugmentationRecipe.project_id == project_id).order_by(AugmentationRecipe.created_at.desc())
    result = await db.execute(stmt)
    recipes = result.scalars().all()

    return [
        AugmentationRecipeResponse(
            id=r.id,
            project_id=r.project_id,
            name=r.name,
            version=r.version,
            pipeline_spec=[TransformStepSpec(**step) for step in r.pipeline_spec],
            created_at=r.created_at,
            updated_at=r.updated_at
        )
        for r in recipes
    ]


@router.post("/augmentation-recipes/preview", response_model=AugmentationPreviewResponse)
async def preview_augmentation_recipe(
    req: AugmentationPreviewRequest,
    db: AsyncSession = Depends(get_db)
):
    # Prefer real project image when media_id is provided (fixes synthetic-only preview gap)
    pil_img = None
    sample_bbox = None
    if req.media_id:
        media = (await db.execute(select(MediaAsset).where(MediaAsset.id == req.media_id))).scalars().first()
        if media and media.file_path and os.path.exists(media.file_path):
            try:
                pil_img = Image.open(media.file_path).convert("RGB")
                # Use first real annotation as bbox if caller didn't supply one
                anns = (await db.execute(select(Annotation).where(Annotation.media_id == media.id).limit(1))).scalars().all()
                if anns:
                    sample_bbox = dict(anns[0].bbox)
            except Exception:
                pil_img = None
    if pil_img is None:
        pil_img, sample_bbox = create_sample_preview_image()
    bbox_dict = req.sample_bbox or sample_bbox
    original_b64 = image_to_base64(pil_img)

    img_w, img_h = pil_img.size
    img_np = np.array(pil_img)

    # Convert bbox dict {x, y, w, h} to pascal_voc [x_min, y_min, x_max, y_max]
    x_min = max(0.0, bbox_dict["x"])
    y_min = max(0.0, bbox_dict["y"])
    x_max = min(float(img_w), bbox_dict["x"] + bbox_dict["w"])
    y_max = min(float(img_h), bbox_dict["y"] + bbox_dict["h"])

    pascal_bboxes = [(x_min, y_min, x_max, y_max)]
    category_ids = [1]

    pipeline_dicts = [step.model_dump() for step in req.pipeline_spec]

    try:
        tx_img_np, tx_bboxes = apply_augmentation_to_image(img_np, pascal_bboxes, category_ids, pipeline_dicts)
        tx_pil = Image.fromarray(tx_img_np)
        tx_b64 = image_to_base64(tx_pil)

        tx_annotations = []
        if len(tx_bboxes) > 0:
            tb = tx_bboxes[0]
            new_x = float(tb[0])
            new_y = float(tb[1])
            new_w = float(tb[2] - tb[0])
            new_h = float(tb[3] - tb[1])

            tx_annotations.append(
                TransformedAnnotation(
                    annotation_type="box",
                    bbox={"x": new_x, "y": new_y, "w": new_w, "h": new_h},
                    coordinates={"x": new_x, "y": new_y, "w": new_w, "h": new_h}
                )
            )

        return AugmentationPreviewResponse(
            transformed_image_base64=tx_b64,
            original_image_base64=original_b64,
            transformed_annotations=tx_annotations
        )
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Augmentation preview failed: {str(e)}")


@router.post("/augmentation-recipes/{recipe_id}/batch-preview")
async def batch_preview_augmentation(
    recipe_id: str,
    sample_limit: int = 8,
    db: AsyncSession = Depends(get_db)
):
    """Generates batch augmentation previews and label survival rate stats across project assets."""
    from services.api.services.batch_augmentation_service import run_batch_augmentation_preview
    try:
        report = await run_batch_augmentation_preview(recipe_id, db, sample_limit)
        return report
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

