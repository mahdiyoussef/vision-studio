import base64
import io
import numpy as np
from PIL import Image, ImageDraw
import albumentations as A
from typing import Dict, List, Tuple, Any

SUPPORTED_TRANSFORMS = {
    "HorizontalFlip": lambda p=0.5: A.HorizontalFlip(p=p),
    "VerticalFlip": lambda p=0.5: A.VerticalFlip(p=p),
    "RandomRotate90": lambda p=0.5: A.RandomRotate90(p=p),
    "RandomBrightnessContrast": lambda p=0.5, brightness_limit=0.2, contrast_limit=0.2: A.RandomBrightnessContrast(
        p=p, brightness_limit=brightness_limit, contrast_limit=contrast_limit
    ),
    "Blur": lambda p=0.5, blur_limit=7: A.Blur(p=p, blur_limit=blur_limit),
    "CLAHE": lambda p=0.5, clip_limit=4.0: A.CLAHE(p=p, clip_limit=clip_limit),
    "GaussNoise": lambda p=0.5: A.GaussNoise(p=p),
    "Crop": lambda p=1.0, x_min=0, y_min=0, x_max=100, y_max=100: A.Crop(
        x_min=x_min, y_min=y_min, x_max=x_max, y_max=y_max, p=p
    ),
}


def build_albumentations_pipeline(
    pipeline_spec: List[Dict[str, Any]], *, seed: int | None = None, strict: bool = False,
) -> A.Compose:
    transforms = []
    for step in pipeline_spec:
        name = step.get("name")
        params = dict(step.get("params", {}))
        if name in SUPPORTED_TRANSFORMS:
            # Force p=1.0 for predictable preview if p not provided
            if "p" not in params:
                params["p"] = 1.0
            builder = SUPPORTED_TRANSFORMS[name]
            transforms.append(builder(**params))
        elif strict:
            raise ValueError(f"Unsupported augmentation transform: {name}.")

    return A.Compose(
        transforms,
        bbox_params=A.BboxParams(format="pascal_voc", label_fields=["category_ids"]),
        seed=seed,
    )


def apply_augmentation_to_image(
    image_np: np.ndarray,
    bboxes: List[Tuple[float, float, float, float]],
    category_ids: List[int],
    pipeline_spec: List[Dict[str, Any]]
) -> Tuple[np.ndarray, List[Tuple[float, float, float, float]]]:
    """
    Applies Albumentations pipeline to numpy RGB image and pascal_voc bboxes [x_min, y_min, x_max, y_max].
    """
    pipeline = build_albumentations_pipeline(pipeline_spec)
    transformed = pipeline(image=image_np, bboxes=bboxes, category_ids=category_ids)
    return transformed["image"], transformed["bboxes"]


def create_sample_preview_image(width=400, height=300) -> Tuple[Image.Image, Dict[str, float]]:
    """Creates a sample test image with a grid pattern and default bbox."""
    img = Image.new("RGB", (width, height), color=(30, 41, 59))
    draw = ImageDraw.Draw(img)
    draw.rectangle([50, 50, 250, 200], fill=(59, 130, 246), outline=(96, 165, 250), width=2)
    default_bbox = {"x": 50.0, "y": 50.0, "w": 200.0, "h": 150.0}
    return img, default_bbox


def image_to_base64(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("utf-8")
