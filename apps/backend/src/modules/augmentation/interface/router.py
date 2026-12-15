import asyncio
from typing import List
import numpy as np
from PIL import Image
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from apps.backend.src.database.session import get_db
from apps.backend.src.shared.models import Project, MediaAsset, Annotation, AugmentationRecipe
from apps.backend.src.shared.schemas import (
    AugmentationRecipeCreate,
    AugmentationRecipeResponse,
    AugmentationPreviewRequest,
    AugmentationPreviewResponse,
    TransformedAnnotation,
    TransformStepSpec,
)
from apps.backend.src.modules.labeling.domain.annotation_validation import box_geometry
from apps.backend.src.modules.labeling.domain.annotation_state import OBJECT_SHAPES
from apps.backend.src.modules.augmentation.application.augmentation_service import (
    build_albumentations_pipeline,
    create_sample_preview_image,
    image_to_base64,
)

router = APIRouter(tags=["Augmentation & Filters"])


def validated_pipeline(steps):
    for index, step in enumerate(steps, start=1):
        probability = step.params.get("p", 1)
        if type(probability) not in (float, int) or not 0 <= probability <= 1:
            raise HTTPException(422, f"Transform {index} probability must be a number from 0 to 1.")
        for parameter in step.params.values():
            values = parameter if isinstance(parameter, list) else [parameter]
            if not 1 <= len(values) <= 2 or any(type(value) not in (float, int) or not -1e6 <= value <= 1e6 for value in values):
                raise HTTPException(422, f"Transform {index} parameters must use finite numeric values.")
    try:
        return build_albumentations_pipeline([step.model_dump() for step in steps], strict=True)
    except (ValueError, TypeError, OverflowError) as error:
        raise HTTPException(422, "Check the transform names, supported parameters, and parameter ranges.") from error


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

    validated_pipeline(recipe_in.pipeline_spec)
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
    pipeline = validated_pipeline(req.pipeline_spec)
    asset_path = None
    saved_bbox = None
    if req.media_id:
        media = (await db.execute(select(MediaAsset).where(MediaAsset.id == req.media_id))).scalars().first()
        if media is None:
            raise HTTPException(404, "Preview image not found.")
        asset_path = media.file_path
        saved_bbox = await db.scalar(select(Annotation.bbox).where(
            Annotation.media_id == media.id, Annotation.annotation_type.in_(OBJECT_SHAPES),
        ).limit(1))
    bbox = req.sample_bbox
    if req.sample_polygon is not None:
        if bbox is not None:
            raise HTTPException(422, "Choose a sample box or polygon.")
        xs, ys = zip(*req.sample_polygon, strict=True)
        bbox = dict(x=min(xs), y=min(ys), w=max(xs)-min(xs), h=max(ys)-min(ys))
    return await asyncio.to_thread(render_preview, pipeline, asset_path, bbox, saved_bbox)


def preview_annotation(box):
    x, y, right, bottom = map(float, box[:4])
    bbox = {"x": x, "y": y, "w": right - x, "h": bottom - y}
    return TransformedAnnotation(annotation_type="box", bbox=bbox, coordinates=bbox)


def render_preview(pipeline, asset_path, submitted_bbox, saved_bbox):
    if asset_path:
        try:
            with Image.open(asset_path) as image:
                pil_img = image.convert("RGB")
        except FileNotFoundError as error:
            raise HTTPException(404, "The saved preview image is missing.") from error
        except (OSError, Image.DecompressionBombError) as error:
            raise HTTPException(422, "The saved preview image could not be decoded.") from error
        sample_bbox = saved_bbox
    else:
        pil_img, sample_bbox = create_sample_preview_image()
    bbox_dict = submitted_bbox if submitted_bbox is not None else sample_bbox
    original_b64 = image_to_base64(pil_img)

    img_w, img_h = pil_img.size
    img_np = np.array(pil_img)
    pascal_bboxes = []
    if bbox_dict is not None:
        try:
            box = box_geometry(bbox_dict)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        x, y = max(0.0, box["x"]), max(0.0, box["y"])
        right, bottom = min(img_w, box["x"] + box["w"]), min(img_h, box["y"] + box["h"])
        if right <= x or bottom <= y:
            raise HTTPException(422, "The sample box lies outside the preview image.")
        pascal_bboxes.append((x, y, right, bottom))

    try:
        transformed = pipeline(image=img_np, bboxes=pascal_bboxes, category_ids=[1] if pascal_bboxes else [])
        tx_img_np, tx_bboxes = transformed["image"], transformed["bboxes"]
        tx_pil = Image.fromarray(tx_img_np)
        tx_b64 = image_to_base64(tx_pil)

        return AugmentationPreviewResponse(
            transformed_image_base64=tx_b64,
            original_image_base64=original_b64,
            original_annotations=[preview_annotation(box) for box in pascal_bboxes],
            transformed_annotations=[preview_annotation(box) for box in tx_bboxes],
        )
    except (ValueError, TypeError) as error:
        raise HTTPException(422, "The recipe could not be applied to this image. Check the transform settings.") from error


@router.post("/augmentation-recipes/{recipe_id}/batch-preview")
async def batch_preview_augmentation(
    recipe_id: str,
    sample_limit: int = Query(default=8, ge=1, le=32),
    seed: int = Query(default=0, ge=0, le=4294967295),
    db: AsyncSession = Depends(get_db)
):
    """Generates batch augmentation previews and label survival rate stats across project assets."""
    from apps.backend.src.modules.augmentation.application.batch_augmentation_service import run_batch_augmentation_preview
    if await db.scalar(select(AugmentationRecipe.id).where(AugmentationRecipe.id == recipe_id)) is None:
        raise HTTPException(404, "Augmentation recipe not found.")
    return await run_batch_augmentation_preview(recipe_id, db, sample_limit, seed)

