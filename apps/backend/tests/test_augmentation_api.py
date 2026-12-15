import numpy as np
import pytest
from httpx import AsyncClient
from apps.backend.src.modules.augmentation.application.augmentation_service import (
    apply_augmentation_to_image,
    build_albumentations_pipeline,
)


@pytest.mark.asyncio
async def test_albumentations_wrapper_transforms_bbox_coordinates_correctly_on_flip():
    # 400x300 image
    image_np = np.zeros((300, 400, 3), dtype=np.uint8)

    # Box at [50, 50, 150, 150] (x_min, y_min, x_max, y_max)
    bboxes = [(50.0, 50.0, 150.0, 150.0)]
    category_ids = [1]
    pipeline_spec = [{"name": "HorizontalFlip", "params": {"p": 1.0}}]

    tx_img, tx_bboxes = apply_augmentation_to_image(image_np, bboxes, category_ids, pipeline_spec)

    assert len(tx_bboxes) == 1
    # On 400px wide image, horizontal flip of [50, 50, 150, 150] becomes [250, 50, 350, 50] (x_min=400-150=250, x_max=400-50=350)
    tx_box = tx_bboxes[0]
    assert abs(tx_box[0] - 250.0) < 1e-3
    assert abs(tx_box[2] - 350.0) < 1e-3
    assert abs(tx_box[1] - 50.0) < 1e-3
    assert abs(tx_box[3] - 150.0) < 1e-3


@pytest.mark.asyncio
async def test_recipe_json_spec_preserves_transform_order_and_params(client: AsyncClient):
    # Create project
    proj_resp = await client.post(
        "/projects",
        json={
            "name": "Augmentation Test Proj",
            "task_type": "detection",
            "classes": [{"name": "car", "color": "#FF0000"}]
        }
    )
    proj_id = proj_resp.json()["id"]

    pipeline_spec = [
        {"name": "HorizontalFlip", "params": {"p": 0.5}},
        {"name": "RandomBrightnessContrast", "params": {"p": 0.8, "brightness_limit": 0.3}}
    ]

    recipe_resp = await client.post(
        f"/projects/{proj_id}/augmentation-recipes",
        json={
            "name": "recipe-v1",
            "pipeline_spec": pipeline_spec
        }
    )
    assert recipe_resp.status_code == 201
    data = recipe_resp.json()
    assert data["name"] == "recipe-v1"
    assert len(data["pipeline_spec"]) == 2
    assert data["pipeline_spec"][0]["name"] == "HorizontalFlip"
    assert data["pipeline_spec"][1]["name"] == "RandomBrightnessContrast"
    assert data["pipeline_spec"][1]["params"]["brightness_limit"] == 0.3


@pytest.mark.asyncio
async def test_preview_endpoint_returns_transformed_image_and_annotations(client: AsyncClient):
    preview_resp = await client.post(
        "/augmentation-recipes/preview",
        json={
            "pipeline_spec": [
                {"name": "HorizontalFlip", "params": {"p": 1.0}}
            ],
            "sample_bbox": {"x": 50, "y": 50, "w": 100, "h": 100}
        }
    )
    assert preview_resp.status_code == 200
    data = preview_resp.json()
    assert "transformed_image_base64" in data
    assert data["transformed_image_base64"].startswith("data:image/jpeg;base64,")
    assert data["original_annotations"][0]["bbox"] == {"x": 50, "y": 50, "w": 100, "h": 100}
    assert len(data["transformed_annotations"]) == 1
    # Check that bbox x was mirrored
    tx_bbox = data["transformed_annotations"][0]["bbox"]
    assert tx_bbox["x"] != 50.0
