import io
import os
import zipfile
import pytest
from PIL import Image
from httpx import AsyncClient
from apps.backend.src.modules.datasets.application.export_service import is_polygon_self_intersecting


def create_dummy_image_bytes(format="JPEG", size=(400, 300)):
    buf = io.BytesIO()
    img = Image.new("RGB", size, color=(255, 0, 0))
    img.save(buf, format=format)
    buf.seek(0)
    return buf.getvalue()


@pytest.mark.asyncio
async def test_polygon_self_intersection_detection():
    # Simple triangle (valid)
    triangle = [[0, 0], [10, 0], [5, 10]]
    assert is_polygon_self_intersecting(triangle) is False

    # Bowtie shape (self-intersecting)
    bowtie = [[0, 0], [10, 10], [10, 0], [0, 10]]
    assert is_polygon_self_intersecting(bowtie) is True


@pytest.mark.asyncio
async def test_media_upload_rejects_unsupported_mime_types_with_report(client: AsyncClient):
    # Create project first
    proj_resp = await client.post(
        "/projects",
        json={
            "name": "Media Upload Test Proj",
            "task_type": "detection",
            "classes": [{"name": "car", "color": "#FF0000"}]
        }
    )
    assert proj_resp.status_code == 201
    proj_id = proj_resp.json()["id"]

    valid_jpeg = create_dummy_image_bytes("JPEG")
    invalid_txt = b"This is a text file, not an image."

    files = [
        ("files", ("image1.jpg", valid_jpeg, "image/jpeg")),
        ("files", ("document.txt", invalid_txt, "text/plain"))
    ]

    resp = await client.post(f"/projects/{proj_id}/media", files=files)
    assert resp.status_code == 200
    data = resp.json()
    assert data["uploaded_count"] == 1
    assert data["skipped_count"] == 1
    assert data["skipped_files"][0]["filename"] == "document.txt"


@pytest.mark.asyncio
async def test_bulk_import_50_images_all_persisted_with_correct_metadata(client: AsyncClient):
    proj_resp = await client.post(
        "/projects",
        json={
            "name": "Bulk Import 50 Test",
            "task_type": "detection",
            "classes": [{"name": "item", "color": "#00FF00"}]
        }
    )
    proj_id = proj_resp.json()["id"]

    img_bytes = create_dummy_image_bytes("JPEG", size=(320, 240))
    files = [("files", (f"img_{i}.jpg", img_bytes, "image/jpeg")) for i in range(50)]

    resp = await client.post(f"/projects/{proj_id}/media", files=files)
    assert resp.status_code == 200
    data = resp.json()
    assert data["uploaded_count"] == 50
    assert data["skipped_count"] == 0
    assert len(data["media_assets"]) == 50
    assert data["media_assets"][0]["width"] == 320
    assert data["media_assets"][0]["height"] == 240


@pytest.mark.asyncio
async def test_coco_and_yolo_export(client: AsyncClient):
    # Create project & upload image
    proj_resp = await client.post(
        "/projects",
        json={
            "name": "Export Test Project",
            "task_type": "detection",
            "classes": [{"name": "car", "color": "#3B82F6"}, {"name": "person", "color": "#10B981"}]
        }
    )
    proj = proj_resp.json()
    proj_id = proj["id"]
    class_id = proj["classes"][0]["id"]

    # Upload 2 images
    img_bytes = create_dummy_image_bytes("JPEG", size=(640, 480))
    files = [("files", (f"sample_{i}.jpg", img_bytes, "image/jpeg")) for i in range(2)]
    upload_resp = await client.post(f"/projects/{proj_id}/media", files=files)
    media_list = upload_resp.json()["media_assets"]
    media_id = media_list[0]["id"]

    # Add annotations
    ann_resp = await client.post(
        f"/media/{media_id}/annotations",
        json=[{
            "project_class_id": class_id,
            "annotation_type": "box",
            "coordinates": {"x": 50, "y": 60, "w": 100, "h": 120},
            "bbox": {"x": 50, "y": 60, "w": 100, "h": 120},
            "area": 12000.0,
            "is_model_generated": False
        }]
    )
    assert ann_resp.status_code == 200

    # Test COCO export
    coco_resp = await client.post(f"/projects/{proj_id}/export", json={"format": "coco", "train_ratio": 0.8})
    assert coco_resp.status_code == 200
    coco_data = coco_resp.json()
    assert "categories" in coco_data
    assert len(coco_data["categories"]) == 2
    assert len(coco_data["images"]) == 2
    assert len(coco_data["annotations"]) == 1
    assert coco_data["annotations"][0]["bbox"] == [50.0, 60.0, 100.0, 120.0]

    # Test YOLO export (Zip download)
    yolo_resp = await client.post(f"/projects/{proj_id}/export", json={"format": "yolo", "train_ratio": 0.5})
    assert yolo_resp.status_code == 200
    assert yolo_resp.headers["content-type"] == "application/zip"

    # Verify Zip contents
    zip_bytes = io.BytesIO(yolo_resp.content)
    with zipfile.ZipFile(zip_bytes) as z:
        filenames = z.namelist()
        assert "data.yaml" in filenames
        assert any(f.startswith("labels/") for f in filenames)
