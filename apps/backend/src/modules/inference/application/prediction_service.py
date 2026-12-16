import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from apps.backend.src.modules.inference.application.inference_service import (
    run_image_inference,
)
from apps.backend.src.modules.media.application.image_ingestion import (
    MAX_IMAGE_BYTES,
    UploadTooLarge,
    copy_upload,
    normalize_image,
)
from apps.backend.src.modules.training.infrastructure.ml_execution import (
    MLUnavailable,
)
from fastapi import HTTPException
from PIL import Image


async def predict(image_path, checkpoint, class_map, default_id, *, demo_mode=False):
    try:
        return await asyncio.to_thread(
            run_image_inference, image_path, checkpoint, class_map, default_id, demo_mode=demo_mode,
        )
    except MLUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


def prepare_inference_image(source, directory):
    staging = directory / "upload"
    copy_upload(source, staging, MAX_IMAGE_BYTES)
    _, _, suffix, _, _ = normalize_image(staging)
    path = directory / f"image{suffix}"
    staging.replace(path)
    return str(path)


async def predict_upload(file, checkpoint, classes, default_id, *, demo_mode=False):
    if file.size is not None and file.size > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Choose an image no larger than 64 MiB.")
    with TemporaryDirectory(prefix="visionstudio-inference-") as directory:
        try:
            path = await asyncio.to_thread(prepare_inference_image, file.file, Path(directory))
        except UploadTooLarge as exc:
            raise HTTPException(413, "Choose an image no larger than 64 MiB.") from exc
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise HTTPException(422, "Choose a readable JPEG, PNG, WebP, or BMP image.") from exc
        return await predict(path, checkpoint, classes, default_id, demo_mode=demo_mode)
