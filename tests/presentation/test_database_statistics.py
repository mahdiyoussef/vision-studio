import io
from datetime import datetime, timedelta, timezone

import mongomock
import numpy as np
import pytest

from vision_studio.domain.entities.detection import Detection
from vision_studio.domain.value_objects.bounding_box import BoundingBox
from vision_studio.domain.value_objects.class_label import ClassLabel
from vision_studio.presentation.api.app import create_app
from vision_studio.presentation.api.routes import inference


@pytest.fixture
def client_db(monkeypatch, tmp_path):
    monkeypatch.setenv("VISIONSTUDIO_MODEL_DIR", str(tmp_path))
    (tmp_path / "model.pt").touch()
    db = mongomock.MongoClient()["verification"]
    app = create_app()
    app.container.db.override(db)

    class MeasuredFixtureAdapter:
        def load(self, weights_path, device):
            assert weights_path == tmp_path / "model.pt"

        def predict(self, frame, conf_threshold):
            if not frame.any():
                return []
            return [
                Detection("a", "", ClassLabel(0, "bearing"), 0.9, BoundingBox(0, 0, 8, 8)),
                Detection("b", "", ClassLabel(0, "bearing"), 0.3, BoundingBox(0, 0, 3, 3)),
                Detection("c", "", ClassLabel(1, "spacer"), 0.6, BoundingBox(1, 1, 3, 3)),
            ]

    from dependency_injector import providers
    app.container.model_registry.override(providers.Object({"yolo": MeasuredFixtureAdapter}))
    app.container.active_learning.override(providers.Object(None))
    monkeypatch.setattr(inference.cv2, "imdecode", lambda image, flags: np.full((2, 2, 3), image[0], dtype=np.uint8), raising=False)
    client = app.test_client()
    token = client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin"}).json["token"]
    client.environ_base["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    yield client, db
    app.container.unwire()


def project(client, name, weights="model.pt"):
    response = client.post("/api/v1/projects", json={
        "name": name, "domain_config": {"model_weights_path": weights},
    })
    assert response.status_code == 201, response.json
    return response.json["id"]


def analytics(client, project_id, **filters):
    return client.get("/api/v1/analytics/", query_string={"project_id": project_id, **filters})


def experiment(client, project_id, name):
    return client.post("/api/v1/analytics/experiments", query_string={"project_id": project_id}, json={"name": name})


def predict(client, project_id, experiment_id, byte):
    return client.post("/api/v1/inference/predict", data={
        "project_id": project_id, "experiment_id": experiment_id, "image": (io.BytesIO(byte), "test.jpg"),
    })


def test_project_starts_empty_and_rejects_invalid_filters(client_db):
    client, db = client_db
    assert client.get("/api/v1/projects").json == []
    project_id = project(client, "Empty project")
    empty = analytics(client, project_id).json
    assert empty["kpi"] == {
        "total_inferences": 0, "avg_confidence": None, "low_confidence_count": 0, "queued_for_review": 0,
    }
    assert empty["daily_inferences"] == empty["class_distribution"] == []
    assert analytics(client, project_id, days="0").status_code == 400
    assert analytics(client, "missing").status_code == 404
    assert analytics(client, project_id, experiment_id="missing").status_code == 404
    assert experiment(client, project_id, "   ").status_code == 400
    assert db.inference_observations.count_documents({}) == 0


def test_only_saved_real_observations_count_in_their_project_and_experiment(client_db):
    client, db = client_db
    first = project(client, "First")
    second = project(client, "Second")
    empty_config = project(client, "No model", "")
    a = experiment(client, first, " A ").json
    b = experiment(client, first, "B").json
    assert a["name"] == "A"
    response = predict(client, first, a["id"], b"\x01")
    assert response.status_code == 200, response.json
    assert predict(client, first, b["id"], b"\x00").status_code == 200
    assert predict(client, second, a["id"], b"\x01").status_code == 404
    assert predict(client, empty_config, "", b"\x01").status_code == 404
    assert client.post("/api/v1/inference/predict", data={
        "project_id": empty_config, "image": (io.BytesIO(b"\x01"), "test.jpg"),
    }).status_code == 400
    now = datetime.now(timezone.utc)
    db.inference_observations.insert_many([
        {"project_id": first, "recorded_at": now, "predictions": [{"name": "legacy", "confidence": 1}]},
        {"project_id": first, "schema_version": 1, "recorded_at": now, "predictions": [{"name": "invalid", "confidence": 1.2}]},
        {"project_id": first, "schema_version": 1, "recorded_at": now - timedelta(days=9), "predictions": []},
    ])

    result = analytics(client, first).json
    assert result["kpi"] == {
        "total_inferences": 2, "avg_confidence": 60.0, "low_confidence_count": 1, "queued_for_review": 0,
    }
    assert sum(item["count"] for item in result["daily_inferences"]) == 2
    assert result["class_distribution"] == [
        {"name": "bearing", "count": 2, "percent": 66.7},
        {"name": "spacer", "count": 1, "percent": 33.3},
    ]
    assert analytics(client, first, days=30).json["kpi"]["total_inferences"] == 3
    assert analytics(client, first, experiment_id=a["id"]).json["kpi"]["total_inferences"] == 1
    assert analytics(client, first, experiment_id=b["id"]).json["kpi"]["avg_confidence"] is None
    assert analytics(client, second).json["kpi"]["total_inferences"] == 0
    assert analytics(client, second, experiment_id=a["id"]).status_code == 404


def test_new_project_model_configuration_persists(client_db):
    client, _ = client_db
    for invalid_path in ("../escape.pt", ["model.pt"]):
        response = client.post("/api/v1/projects", json={
            "name": "Invalid", "domain_config": {"model_weights_path": invalid_path},
        })
        assert response.status_code == 400
    project_id = project(client, "Config", "")
    url = f"/api/v1/projects/{project_id}/model"
    config = {"domain_name": "Parts", "model_type": "yolo", "model_weights_path": "model.pt"}
    assert client.put(url, json={**config, "model_weights_path": "../escape.pt"}).status_code == 400
    assert client.put(url, json=config).status_code == 200
    assert client.get(f"/api/v1/projects/{project_id}").json["domain_config"]["model_weights_path"] == "model.pt"
