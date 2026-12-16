import json
import logging
from pathlib import Path

import pytest

from apps.backend.src.shared import errors
from apps.backend.src.modules.labeling.interface import lint_router as health
from apps.backend.src.modules.inference.application import prediction_service as inference
from apps.backend.src.modules.labeling.domain import annotation_validation
from apps.backend.src.modules.inference.application.inference_sources import SourceUnavailable
from test_studio_features import _make_project, _png_bytes, _upload


pytestmark = pytest.mark.asyncio


def assert_error(response, status, code):
    assert response.status_code == status, response.text
    error = response.json()["error"]
    assert error["code"] == code
    assert error["request_id"] == response.headers["X-Request-ID"]
    assert len(error["request_id"]) == 32
    return error


async def test_malformed_and_strict_json_report_fields_without_raw_values(client):
    malformed = await client.post("/projects", content='{"name":',
                                  headers={"Content-Type": "application/json", "X-Request-ID": "untrusted"})
    error = assert_error(malformed, 422, "validation_failed")
    assert error["request_id"] != "untrusted"
    assert error["issues"][0]["type"] == "json_invalid"
    result = await client.post("/projects", json={
        "name": "   ", "task_type": "private-test-value", "unexpected": "private-test-value",
        "classes": [{"name": "car", "color": "private-test-value"}],
    })
    issues = assert_error(result, 422, "validation_failed")["issues"]
    assert {tuple(issue["loc"]) for issue in issues} == {
        ("body", "name"), ("body", "task_type"), ("body", "unexpected"), ("body", "classes", 0, "color"),
    }
    assert all(set(issue) == {"loc", "msg", "type"} for issue in issues)
    assert "private-test-value" not in result.text
    assert result.json()["detail"] == issues
    assert (await client.get("/projects")).json() == []
    missing = assert_error(await client.get("/no-such-route"), 404, "not_found")
    assert missing["request_id"] != error["request_id"]


async def test_request_size_limit_applies_to_declared_and_streamed_bodies(client, monkeypatch):
    monkeypatch.setattr(errors, "JSON_LIMIT", 64)
    oversized = await client.post("/projects", json={"name": "x" * 128})
    assert_error(oversized, 413, "payload_too_large")

    async def stream():
        yield b'{"name":"'
        yield b"x" * 64
        yield b'"}'

    chunked = await client.post("/projects", content=stream(), headers={"Content-Type": "application/json"})
    assert_error(chunked, 413, "payload_too_large")
    invalid_length = await client.post("/projects", content=b"{}", headers={"Content-Length": "-1"})
    assert_error(invalid_length, 400, "invalid_request")
    assert (await client.get("/projects")).json() == []


async def test_unexpected_failure_is_redacted_and_correlated_with_logs(client, monkeypatch, caplog):
    project = await _make_project(client)

    async def fail(*_args):
        raise RuntimeError("secret runtime diagnostic")

    monkeypatch.setattr(health, "run_project_linter", fail)
    with caplog.at_level(logging.ERROR, logger=errors.__name__):
        failed = await client.get(f"/projects/{project['id']}/lint")
    error = assert_error(failed, 500, "internal_error")
    assert error["request_id"] in caplog.text
    assert "RuntimeError" in caplog.text
    assert "secret runtime diagnostic" not in failed.text + caplog.text
    assert (await client.get("/health")).headers["X-Request-ID"] != error["request_id"]


async def test_bad_geometry_preserves_previous_annotation_revision(client, monkeypatch):
    project = await _make_project(client)
    media, = await _upload(client, project["id"], 1)
    endpoint = f"/media/{media['id']}/annotations"
    box = {"x": 10, "y": 12, "w": 20, "h": 40}
    valid = {"project_class_id": project["classes"][0]["id"], "bbox": box,
             "coordinates": box, "area": 5}
    saved = await client.post(endpoint, json=[valid])
    assert saved.status_code == 200, saved.text
    assert saved.json()[0]["area"] == 800
    for invalid in (
        {**valid, "bbox": {**box, "x": 150}, "coordinates": {**box, "x": 150}},
        {**valid, "coordinates": {**box, "w": True}},
        {**valid, "annotation_type": "polygon", "coordinates": {"points": [[10, 12], [30, 52], [10, 52], [30, 12]]}},
        {**valid, "project_class_id": "another-class"},
    ):
        assert_error(await client.post(endpoint, json=[valid, invalid]), 400, "invalid_request")
    assert_error(await client.post(endpoint, json=[{**valid, "is_model_generated": "false"}]), 422, "validation_failed")
    monkeypatch.setattr(annotation_validation, "MAX_POLYGON_VERTICES_PER_WRITE", 5)
    polygon = {**valid, "annotation_type": "polygon", "coordinates": {"points": [[10, 12], [30, 12], [10, 52]]}}
    assert_error(await client.post(endpoint, json=[polygon, polygon]), 422, "validation_failed")
    current = await client.get(endpoint)
    assert current.headers["ETag"] == saved.headers["ETag"]
    assert current.json() == saved.json()


async def test_annotation_import_is_project_scoped_and_atomic(client):
    project = await _make_project(client)
    other = await _make_project(client, "Other project")
    media, = await _upload(client, project["id"], 1)
    rectangle = {"label": "cycle", "shape_type": "rectangle", "points": [[16, 12], [48, 42]]}

    def upload(*shapes):
        return {"file": ("labels.json", json.dumps({"imageWidth": 160, "imageHeight": 120, "shapes": shapes}), "application/json")}

    scoped_url = f"/projects/{project['id']}/media/{media['id']}/import-annotations"
    wrong_url = f"/projects/{other['id']}/media/{media['id']}/import-annotations"
    assert_error(await client.post(wrong_url, files=upload(rectangle)), 404, "not_found")
    invalid = {**rectangle, "points": [[32, 0], [32, 20]]}
    assert_error(await client.post(scoped_url, files=upload(rectangle, invalid)), 422, "validation_failed")
    endpoint = f"/media/{media['id']}/annotations"
    assert (await client.get(endpoint)).json() == []
    assert {label["name"] for label in (await client.get(f"/projects/{project['id']}")).json()["classes"]} == {"car", "ped"}
    saved = await client.post(scoped_url, files=upload(rectangle))
    assert saved.status_code == 200, saved.text
    result, = (await client.get(endpoint)).json()
    assert result["bbox"] == pytest.approx({"x": 16, "y": 12, "w": 32, "h": 30})
    assert result["area"] == pytest.approx(960)


async def test_invalid_training_settings_do_not_enqueue_a_run(client):
    project = await _make_project(client)
    endpoint = f"/projects/{project['id']}/training-runs"
    draft = {"name": "Test run", "model_variant": "yolov8n.pt", "demo_mode": True}
    for config in ("epochs: true", "epochs: 1\nepochs: 2", "lr0: .nan", "batch: 0"):
        assert_error(await client.post(endpoint, json={**draft, "config_yaml": config}), 400, "invalid_request")
    assert_error(await client.post(endpoint, json={**draft, "config_yaml": "epochs: 1", "demo_mode": "false"}),
                 422, "validation_failed")
    assert (await client.get(endpoint)).json() == []


async def test_augmentation_validates_parameters_and_previews_unlabeled_images(client):
    project = await _make_project(client)
    recipe_url = f"/projects/{project['id']}/augmentation-recipes"
    for invalid in (
        {"name": "UnknownTransform"}, {"name": "HorizontalFlip", "params": {"p": 2}},
        {"name": "HorizontalFlip", "params": {"bogus": 1}},
    ):
        request = {"name": "Invalid recipe", "pipeline_spec": [invalid]}
        assert_error(await client.post(recipe_url, json=request), 422, "validation_failed")
    assert (await client.get(recipe_url)).json() == []
    media, = await _upload(client, project["id"], 1)
    preview = {"pipeline_spec": [{"name": "HorizontalFlip"}], "media_id": media["id"]}
    response = await client.post("/augmentation-recipes/preview", json=preview)
    assert response.status_code == 200, response.text
    assert response.json()["original_annotations"] == []
    assert response.json()["transformed_annotations"] == []
    Path(media["file_path"]).unlink()
    assert_error(await client.post("/augmentation-recipes/preview", json=preview), 404, "not_found")
    assert_error(await client.post(f"/media/{media['id']}/infer", params={"demo_mode": "true"}), 404, "not_found")


async def test_uploads_use_content_and_report_corrupt_or_oversized_images(client, monkeypatch):
    project = await _make_project(client)
    files = [("files", ("broken.png", b"not an image", "image/png")),
             ("files", ("valid.jpg", _png_bytes(), "image/jpeg"))]
    result = await client.post(f"/projects/{project['id']}/media", files=files)
    assert result.status_code == 200, result.text
    report = result.json()
    assert report["uploaded_count"] == report["skipped_count"] == 1
    assert report["skipped_files"][0]["reason"] == "Could not decode a supported image."
    assert report["media_assets"][0]["mime_type"] == "image/png"
    assert Path(report["media_assets"][0]["file_path"]).suffix == ".png"
    endpoint = f"/projects/{project['id']}/infer/image"
    invalid = await client.post(endpoint, params={"demo_mode": "true"}, files={"file": files[0][1]})
    assert_error(invalid, 422, "validation_failed")
    monkeypatch.setattr(inference, "MAX_IMAGE_BYTES", 16)
    oversized = await client.post(endpoint, params={"demo_mode": "true"}, files={"file": files[1][1]})
    assert_error(oversized, 413, "payload_too_large")


async def test_offline_camera_neither_adds_media_nor_updates_snapshot_time(client, monkeypatch):
    project = await _make_project(client)
    endpoint = f"/projects/{project['id']}/cameras"
    for url in ("rtsp://", "http://camera.local:70000/video", "https://camera.local/a b"):
        assert_error(await client.post(endpoint, json={"name": "Camera", "rtsp_url": url}), 400, "invalid_request")
    saved = await client.post(endpoint, json={"name": "Camera", "rtsp_url": "rtsp://camera.local/live"})
    assert saved.status_code == 201, saved.text

    def offline(*_args):
        raise SourceUnavailable("private camera diagnostic")

    monkeypatch.setattr("apps.backend.src.modules.inference.infrastructure.camera_service.capture_frame", offline)
    result = await client.post(f"/cameras/{saved.json()['id']}/snapshot")
    assert "Check that the camera is online" in assert_error(result, 503, "unavailable")["message"]
    assert "private camera diagnostic" not in result.text
    assert (await client.get(f"/projects/{project['id']}/media")).json() == []
    assert (await client.get(endpoint)).json()[0]["last_snapshot_at"] is None
