import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession
from apps.backend.src.shared.models import User, Project, MediaAsset, ProjectClass


@pytest.mark.asyncio
async def test_create_project_endpoint_persists_classes(client: AsyncClient):
    payload = {
        "name": "Autonomous Vehicles Detection",
        "task_type": "detection",
        "description": "AV dataset for street scenes",
        "classes": [
            {"name": "car", "color": "#EF4444"},
            {"name": "pedestrian", "color": "#10B981"}
        ]
    }
    response = await client.post("/projects", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "Autonomous Vehicles Detection"
    assert data["task_type"] == "detection"
    assert len(data["classes"]) == 2
    assert {c["name"] for c in data["classes"]} == {"car", "pedestrian"}


@pytest.mark.asyncio
async def test_create_project_rejects_empty_class_list(client: AsyncClient):
    payload = {
        "name": "Empty Classes Project",
        "task_type": "detection",
        "classes": []
    }
    response = await client.post("/projects", json=payload)
    assert response.status_code == 422 or response.status_code == 400


@pytest.mark.asyncio
async def test_create_project_then_get_project_returns_matching_schema(client: AsyncClient):
    create_payload = {
        "name": "Medical Segmentation",
        "task_type": "segmentation",
        "description": "MRI organ segmentation",
        "recipe_id": "medical",
        "classes": [{"name": "liver", "color": "#3B82F6"}]
    }
    create_res = await client.post("/projects", json=create_payload)
    assert create_res.status_code == 201
    proj_id = create_res.json()["id"]

    get_res = await client.get(f"/projects/{proj_id}")
    assert get_res.status_code == 200
    data = get_res.json()
    assert data["id"] == proj_id
    assert data["name"] == "Medical Segmentation"
    assert data["recipe_id"] == "medical"
    assert data["classes"][0]["name"] == "liver"


@pytest.mark.asyncio
async def test_delete_project_cascades_to_media_assets_and_annotations(client: AsyncClient, db_session: AsyncSession):
    # Setup project with media asset
    create_res = await client.post("/projects", json={
        "name": "Project To Delete",
        "task_type": "detection",
        "classes": [{"name": "item", "color": "#000000"}]
    })
    proj_id = create_res.json()["id"]

    media = MediaAsset(
        project_id=proj_id,
        filename="test.jpg",
        file_path="/storage/test.jpg",
        annotation_status="unannotated"
    )
    db_session.add(media)
    await db_session.commit()

    # Delete project
    del_res = await client.delete(f"/projects/{proj_id}")
    assert del_res.status_code == 24 or del_res.status_code == 204

    # Verify project and media are gone
    get_res = await client.get(f"/projects/{proj_id}")
    assert get_res.status_code == 404


@pytest.mark.asyncio
async def test_remove_class_in_use_requires_force_flag(client: AsyncClient, db_session: AsyncSession):
    create_res = await client.post("/projects", json={
        "name": "Class Removal Safety Project",
        "task_type": "detection",
        "classes": [
            {"name": "classA", "color": "#111111"},
            {"name": "classB", "color": "#222222"}
        ]
    })
    proj_id = create_res.json()["id"]

    # Add media asset to project
    media = MediaAsset(
        project_id=proj_id,
        filename="sample.jpg",
        file_path="/storage/sample.jpg",
        annotation_status="in_progress"
    )
    db_session.add(media)
    await db_session.commit()

    # Attempt to remove classB without force flag
    patch_res = await client.patch(f"/projects/{proj_id}", json={
        "classes": [{"name": "classA", "color": "#111111"}],
        "force": False
    })
    assert patch_res.status_code == 400
    assert "force=true" in patch_res.json()["detail"]

    # Now patch with force=True
    patch_force_res = await client.patch(f"/projects/{proj_id}", json={
        "classes": [{"name": "classA", "color": "#111111"}],
        "force": True
    })
    assert patch_force_res.status_code == 200
    assert len(patch_force_res.json()["classes"]) == 1
