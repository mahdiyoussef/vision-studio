"""Seeded before and after previews using stored images and label geometry."""

import asyncio
import hashlib
from collections import Counter

import numpy as np
from PIL import Image, ImageDraw, ImageOps
from apps.backend.src.shared.models import AugmentationRecipe, MediaAsset, ProjectClass
from apps.backend.src.modules.augmentation.application.augmentation_service import (
    build_albumentations_pipeline,
    image_to_base64,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


def _label_sources(annotations, dimensions, scaled_dimensions):
    width, height = dimensions
    preview_width, preview_height = scaled_dimensions
    scales = (preview_width / width, preview_height / height)
    boxes, ids, masks, polygon_ids = [], [], [], []
    for index, row in enumerate(annotations):
        if row.annotation_type == "polygon":
            try:
                points = [tuple(point) if not isinstance(point, dict) else (point["x"], point["y"])
                          for point in row.coordinates.get("points", [])]
                if len(points) < 3:
                    continue
                mask = Image.new("L", scaled_dimensions)
                ImageDraw.Draw(mask).polygon([(x * scales[0], y * scales[1]) for x, y in points], fill=1)
                if mask.getbbox():
                    masks.append(np.array(mask))
                    polygon_ids.append(index)
            except (TypeError, ValueError, KeyError, OverflowError):
                continue
        else:
            x, y, w, h = (row.bbox.get(key, 0.0) for key in ("x", "y", "w", "h"))
            corners = (
                max(0.0, x) * scales[0], max(0.0, y) * scales[1],
                min(width, x + w) * scales[0], min(height, y + h) * scales[1],
            )
            if corners[2] > corners[0] and corners[3] > corners[1]:
                boxes.append(corners)
                ids.append(index)
    return boxes, ids, masks, polygon_ids


def _preview_image(media, spec, seed):
    with Image.open(media.file_path) as image:
        source = ImageOps.exif_transpose(image).convert("RGB")
    dimensions = source.size
    source.thumbnail((1024, 1024))
    boxes, label_ids, masks, polygon_ids = _label_sources(media.annotations, dimensions, source.size)
    local_seed = int.from_bytes(hashlib.sha256(f"{seed}:{media.id}".encode()).digest()[:4], "big")
    pipeline = build_albumentations_pipeline(spec, seed=local_seed, strict=True)
    data = {"image": np.array(source), "bboxes": boxes, "category_ids": label_ids}
    if masks:
        data["masks"] = masks
    result = pipeline(**data)
    retained = {int(index) for index in result["category_ids"]}
    retained.update(
        index for index, mask in zip(polygon_ids, result.get("masks", []), strict=True) if np.any(mask)
    )
    return image_to_base64(source), image_to_base64(Image.fromarray(result["image"])), retained


CAPTURE_CONDITION_PROFILES = {
    "low_light": [{"name": "RandomBrightnessContrast", "params": {"brightness_limit": [-0.35, -0.1], "contrast_limit": [-0.2, 0.1], "p": 1.0}}],
    "motion_blur": [{"name": "Blur", "params": {"blur_limit": 7, "p": 1.0}}],
    "weather_glare": [{"name": "RandomBrightnessContrast", "params": {"brightness_limit": [0.15, 0.35], "contrast_limit": [0.1, 0.25], "p": 1.0}}],
}


async def run_batch_augmentation_preview(
    recipe_id: str, db: AsyncSession, sample_limit: int = 8, seed: int = 0,
):
    recipe = await db.get(AugmentationRecipe, recipe_id)
    if not recipe:
        raise ValueError(f"Augmentation recipe not found: {recipe_id}")
    media = (await db.scalars(
        select(MediaAsset).where(MediaAsset.project_id == recipe.project_id)
        .order_by(MediaAsset.created_at, MediaAsset.id).limit(sample_limit),
    )).all()
    names = dict((await db.execute(
        select(ProjectClass.id, ProjectClass.name).where(ProjectClass.project_id == recipe.project_id),
    )).all())

    samples = []
    totals = Counter()
    survivors = Counter()
    for image in media:
        sample = {"media_id": image.id, "filename": image.filename, "original_boxes": len(image.annotations)}
        try:
            before, after, kept = await asyncio.to_thread(_preview_image, image, recipe.pipeline_spec, seed)
        except (OSError, ValueError, TypeError, RuntimeError) as error:
            samples.append({**sample, "error": "Image file is unavailable." if isinstance(error, OSError) else str(error)})
            continue
        totals.update(row.project_class_id for row in image.annotations)
        survivors.update(image.annotations[index].project_class_id for index in kept)
        samples.append({
            **sample, "before_url": before, "after_url": after, "surviving_boxes": len(kept),
            "survival_rate": len(kept) / len(image.annotations) if image.annotations else None,
        })

    per_class = [
        {"class_id": class_id, "name": names.get(class_id, "Unknown"),
         "original": count, "surviving": survivors[class_id]}
        for class_id, count in sorted(totals.items())
    ]
    survival_warnings = [
        {
            "class_id": row["class_id"],
            "class_name": row["name"],
            "original": row["original"],
            "surviving": row["surviving"],
            "lost": row["original"] - row["surviving"],
            "survival_rate": round(row["surviving"] / row["original"], 4) if row["original"] else 1.0,
            "severity": "critical" if row["surviving"] == 0 else "warning",
            "message": f"Class '{row['name']}' lost {row['original'] - row['surviving']} of {row['original']} boxes under seed {seed}.",
        }
        for row in per_class
        if row["surviving"] < row["original"]
    ]

    return {
        "recipe_id": recipe_id, "seed": seed, "total_samples": len(samples),
        "overall_survival_rate": survivors.total() / totals.total() if totals else None,
        "samples": samples,
        "per_class": per_class,
        "survival_warnings": survival_warnings,
    }
