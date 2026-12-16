import asyncio
import pytest
from httpx import AsyncClient
from apps.backend.src.modules.training.application.training_service import validate_training_yaml


def test_yaml_schema_validation_flags_unknown_keys():
    bad_yaml = """
epochs: 50
epocsh: 100
batch: 16
"""
    with pytest.raises(ValueError) as excinfo:
        validate_training_yaml(bad_yaml)
    assert "Unknown training configuration key" in str(excinfo.value)


def test_yaml_schema_validation_flags_wrong_types():
    bad_type_yaml = """
epochs: "fifty"
batch: 16
"""
    with pytest.raises(ValueError) as excinfo:
        validate_training_yaml(bad_type_yaml)
    assert "Invalid type for 'epochs'" in str(excinfo.value)


@pytest.mark.asyncio
async def test_create_training_run_persists_config_and_queued_status(client: AsyncClient):
    # Create project
    proj_resp = await client.post(
        "/projects",
        json={
            "name": "Training Test Proj",
            "task_type": "detection",
            "classes": [{"name": "car", "color": "#FF0000"}]
        }
    )
    proj_id = proj_resp.json()["id"]

    valid_yaml = """
epochs: 3
batch: 8
model_variant: yolov8n.pt
"""
    resp = await client.post(
        f"/projects/{proj_id}/training-runs",
        json={
            "name": "run-001",
            "model_variant": "yolov8n.pt",
            "demo_mode": True,
            "config_yaml": valid_yaml
        }
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["name"] == "run-001"
    assert data["status"] in ["queued", "running"]
    assert "epochs: 3" in data["config_yaml"]

    # Wait briefly for background execution
    await asyncio.sleep(2.0)

    # Check run details
    run_id = data["id"]
    get_resp = await client.get(f"/training-runs/{run_id}")
    assert get_resp.status_code == 200
    run_data = get_resp.json()
    assert run_data["status"] in ["queued", "running", "completed"]
    assert isinstance(run_data["metrics_history"], list)


@pytest.mark.asyncio
async def test_cancel_endpoint_stops_running_job_and_updates_status(client: AsyncClient):
    proj_resp = await client.post(
        "/projects",
        json={
            "name": "Cancel Training Proj",
            "task_type": "detection",
            "classes": [{"name": "car", "color": "#FF0000"}]
        }
    )
    proj_id = proj_resp.json()["id"]

    valid_yaml = """
epochs: 20
batch: 4
"""
    resp = await client.post(
        f"/projects/{proj_id}/training-runs",
        json={
            "name": "long-run",
            "model_variant": "yolov8n.pt",
            "demo_mode": True,
            "config_yaml": valid_yaml
        }
    )
    run_id = resp.json()["id"]

    # Cancel immediately
    cancel_resp = await client.post(f"/training-runs/{run_id}/cancel")
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "cancelled"

    get_resp = await client.get(f"/training-runs/{run_id}")
    assert get_resp.json()["status"] == "cancelled"
