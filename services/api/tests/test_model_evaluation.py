import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from services.api.models import DatasetVersion, TrainingRun
from services.api.services import dataset_version_service, model_evaluation
from services.api.services.frozen_dataset import freeze_dataset, manifest_hash
from services.api.services.ml_execution import MLUnavailable
from services.api.services.model_evaluation import Detection, box, summarize_detections
from test_studio_features import _make_project


def test_average_precision_and_confusion_handle_duplicates_and_wrong_classes():
    target = Detection(0, box(0, 0, 12, 12))
    predictions = {
        1: [Detection(0, target.bbox, 0.9), Detection(0, target.bbox, 0.8)],
        2: [Detection(1, target.bbox, 0.7)],
        3: [],
    }
    images = [{"id": i, "file_name": f"{i}.png"} for i in predictions]
    result = summarize_detections(["car", "bus"], images, {1: [target], 2: [target], 3: [target]}, predictions)
    assert result["map50"] == pytest.approx(34 / 101)
    assert result["map50_95"] == result["map50"]
    assert result["confusion"] == {
        "classes": ["car", "bus"],
        "matrix": [[1, 1], [0, 0]],
        "background_row": [1, 0],
        "background_col": [1, 0],
    }
    assert [item["false_positives"] for item in result["errors"]] == [{"car": 1}, {"bus": 1}, {}]
    assert [item["misses"] for item in result["errors"]] == [{}, {"car": 1}, {"car": 1}]
    assert "bus" not in result["curves"]


def test_multiple_iou_thresholds_and_review_confidence_are_independent():
    labels = {1: [Detection(0, box(0, 0, 10, 10))]}
    predictions = {1: [Detection(0, box(0, 0, 6, 10), 0.2)]}
    result = summarize_detections(["car"], [{"id": 1, "file_name": "1.png"}], labels, predictions)
    assert result["map50"] == 1.0
    assert result["map50_95"] == pytest.approx(0.3)
    assert result["confusion"]["background_col"] == [1]


def test_validation_predictor_checks_class_order_and_runs_on_cpu(monkeypatch, tmp_path):
    calls = []
    result = SimpleNamespace(
        names={0: "car"},
        boxes=SimpleNamespace(data=SimpleNamespace(tolist=lambda: [[1, 2, 4, 6, 0.9, 0]])),
    )

    class YOLO:
        def __init__(self, path, task):
            assert Path(path) == tmp_path / "model.onnx"
            assert task == "detect"

        def predict(self, path, **kwargs):
            calls.append(Path(path))
            assert kwargs == {"device": "cpu", "imgsz": 640, "conf": 0.001, "verbose": False}
            return [result]

    monkeypatch.setitem(sys.modules, "ultralytics", SimpleNamespace(YOLO=YOLO))
    monkeypatch.setitem(sys.modules, "onnxruntime", SimpleNamespace(
        __version__="fixture", get_available_providers=lambda: ["CPUExecutionProvider"],
    ))
    args = (tmp_path / "model.onnx", tmp_path, [{"id": 2, "suffix": ".png"}], ["car"])
    detections, latency, runtime = model_evaluation.predict_validation(*args)
    assert calls == [tmp_path / "images" / "val" / "2.png"] * 2
    assert detections == {2: [Detection(0, box(1, 2, 3, 4), 0.9)]}
    assert latency >= 0 and runtime == "ONNX Runtime fixture (CPU)"

    result.names = {0: "different class"}
    with pytest.raises(MLUnavailable, match="CPU ONNX evaluation failed"):
        model_evaluation.predict_validation(*args)


async def create_frozen_fixture(db, project_id, tmp_path, monkeypatch):
    blobs = tmp_path / "blobs"
    monkeypatch.setattr(dataset_version_service, "SNAPSHOT_BLOBS", blobs)
    images = []
    for index, color in enumerate(["red", "blue"], start=1):
        path = tmp_path / f"{index}.png"
        Image.new("RGB", (20, 20), color).save(path)
        images.append({
            "id": index, "file_name": path.name, "source_path": str(path), "width": 20, "height": 20,
            "media_id": f"media-{index}",
        })
    manifest = freeze_dataset({
        "images": images, "categories": [{"id": 1, "name": "car"}],
        "annotations": [{"image_id": i, "category_id": 1, "bbox": [0, 0, 10, 10]} for i in (1, 2)],
    }, 0.5, blobs)
    snapshot = DatasetVersion(
        project_id=project_id, version=1, manifest=manifest, sha256=manifest_hash(manifest),
    )
    db.add(snapshot)
    await db.commit()
    return snapshot


async def test_measured_benchmarks_gate_promotion_and_audit_rollback(client, db_session, tmp_path, monkeypatch):
    project_id = (await _make_project(client, "Measured release"))["id"]
    snapshot = await create_frozen_fixture(db_session, project_id, tmp_path, monkeypatch)
    digest = snapshot.sha256
    val_image = next(item for item in snapshot.manifest["images"] if item["split"] == "val")
    run_ids, checkpoints = [], []
    for index in (1, 2):
        checkpoint = tmp_path / f"model-{index}.pt"
        checkpoint.write_bytes(f"checkpoint {index}".encode())
        checkpoints.append(checkpoint)
        run = TrainingRun(
            project_id=project_id, dataset_version_id=snapshot.id, name=f"Run {index}",
            status="completed", execution_mode="real", checkpoint_path=str(checkpoint), config_yaml="epochs: 1",
        )
        db_session.add(run)
        await db_session.flush()
        run_ids.append(run.id)
    await db_session.commit()

    models = []
    for run_id in run_ids:
        response = await client.post(f"/projects/{project_id}/models", json={"training_run_id": run_id})
        assert response.status_code == 201, response.text
        models.append(response.json()["id"])

    async def stage(model_id, value):
        return await client.patch(f"/models/{model_id}/stage", json={"stage": value})

    for model in models:
        assert (await stage(model, "Staging")).status_code == 200
    assert (await stage(models[0], "Production")).status_code == 409

    stored_artifacts = []

    def fake_export(checkpoint, directory, fmt):
        assert Path(checkpoint) in checkpoints and fmt == "onnx"
        artifact = tmp_path / f"{directory}.onnx"
        artifact.write_bytes(Path(checkpoint).read_bytes() + b" exported fixture")
        stored_artifacts.append(artifact)
        return {"path": str(artifact), "size_mb": 0.001}

    def fake_predict(artifact, root, images, classes):
        assert artifact.exists() and classes == ["car"] and images == [val_image]
        assert len(list((root / "images" / "val").iterdir())) == 1
        assert len(list((root / "images" / "train").iterdir())) == 1
        # Correct box followed by an unrelated false positive for the error queue.
        return {val_image["id"]: [
            Detection(0, box(0, 0, 10, 10), 0.9),
            Detection(0, box(14, 14, 5, 5), 0.5),
        ]}, 8.2, "test runtime"

    monkeypatch.setattr(model_evaluation, "export_model", fake_export)
    monkeypatch.setattr(model_evaluation, "predict_validation", fake_predict)
    measure = f"/projects/{project_id}/benchmark"
    evaluations = []
    for run_id in run_ids:
        response = await client.post(measure, params={"training_run_id": run_id}, json={})
        assert response.status_code == 200, response.text
        evaluation = response.json()[0]
        assert evaluation["dataset_sha256"] == digest and evaluation["measurement_status"] == "measured"
        assert evaluation["validation_images"] == 1 and evaluation["latency_ms"] == 8.2
        assert evaluation["map50"] == evaluation["map50_95"] == 1.0
        evaluations.append(evaluation["id"])

    listing = await client.get(f"{measure}s")
    assert {item["id"] for item in listing.json()} == set(evaluations)
    assert all(item["measurement_status"] == "measured" for item in listing.json())
    metrics = f"/training-runs/{run_ids[0]}/metrics"
    matrix = (await client.get(f"{metrics}/confusion-matrix")).json()
    assert matrix["matrix"] == [[1]] and matrix["background_row"] == [1] and matrix["curve_classes"] == ["car"]
    curve = (await client.get(f"{metrics}/pr-curves/car")).json()
    assert len(curve["points"]) == 101 and curve["auc"] == 1
    assert (await client.get(f"{metrics}/pr-curves/absent")).status_code == 404
    errors = (await client.get(f"{metrics}/prediction-errors")).json()
    assert errors["images"] == [{
        "image_id": val_image["id"], "media_id": val_image["media_id"],
        "filename": val_image["file_name"], "false_positives": {"car": 1}, "misses": {},
    }]

    assert (await stage(models[0], "Production")).status_code == 200
    assert (await stage(models[1], "Production")).status_code == 200
    card = (await client.get(f"/models/{models[1]}/card")).json()
    assert card["artifact_sha256"] == model_evaluation.checksum(stored_artifacts[1])
    assert card["rollback_model_id"] == models[0]
    assert card["history"][0]["evaluation_id"] == evaluations[1]
    assert card["history"][0]["action"] == "promoted"

    rollback = f"/models/{models[1]}/rollback"
    original = stored_artifacts[0].read_bytes()
    stored_artifacts[0].write_bytes(b"corrupt")
    assert (await client.post(rollback)).status_code == 409
    stored_artifacts[0].write_bytes(original)
    response = await client.post(rollback)
    assert response.status_code == 200 and response.json()["id"] == models[0]
    states = (await client.get(f"/projects/{project_id}/models")).json()
    assert {item["id"]: item["stage"] for item in states} == {models[0]: "Production", models[1]: "Archived"}
    card = (await client.get(f"/models/{models[0]}/card")).json()
    assert card["history"][0]["action"] == "rolled_back"
    assert card["history"][0]["replaced_model_id"] == models[1]
    assert card["history"][0]["evaluation_id"] == evaluations[0]
    assert (await client.post(rollback)).status_code == 409


def test_unlabeled_or_corrupted_snapshot_produces_no_export(tmp_path, monkeypatch):
    monkeypatch.setattr(model_evaluation, "export_model", lambda *_: pytest.fail("exported invalid data"))
    manifest = {
        "format": "visionstudio.frozen-dataset.v1", "categories": [{"id": 1, "name": "car"}],
        "annotations": [], "images": [{"id": 1, "split": "train"}, {"id": 2, "split": "val"}],
    }
    with pytest.raises(ValueError, match="manifest failed"):
        model_evaluation.evaluate_checkpoint(None, manifest, "incorrect-digest", "fixture")
    with pytest.raises(ValueError, match="needs at least one labeled object"):
        model_evaluation.evaluate_checkpoint(None, manifest, manifest_hash(manifest), "fixture")
