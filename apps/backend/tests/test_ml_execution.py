import asyncio
import copy
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, inspect, select, text

from apps.backend.src.main import ensure_training_execution_mode
from apps.backend.src.shared.models import Annotation, BenchmarkResult, InferenceLog, ModelVersion, TrainingRun
from apps.backend.src.modules.mlops.application import export_benchmark_service
from apps.backend.src.modules.inference.application import inference_service
from apps.backend.src.modules.training.infrastructure import yolo_runner
from apps.backend.src.modules.training.infrastructure.ml_execution import MLUnavailable
from test_studio_features import _make_project, _png_bytes, _upload


async def wait_for_run(client, run_id):
    async def wait():
        while True:
            response = await client.get(f"/training-runs/{run_id}")
            assert response.status_code == 200, response.text
            if response.json()["status"] in {"completed", "failed", "cancelled"}:
                return response.json()
            await asyncio.sleep(0.02)

    return await asyncio.wait_for(wait(), timeout=5)


async def completed_run(db, project_id, path, mode="real"):
    run = TrainingRun(
        project_id=project_id, name=f"{mode} fixture", status="completed",
        config_yaml="epochs: 1", execution_mode=mode, checkpoint_path=str(path),
    )
    db.add(run)
    await db.commit()
    return run


async def test_missing_runtime_fails_real_training_without_simulated_metrics(client, monkeypatch):
    monkeypatch.delenv("VISION_STUDIO_FORCE_SIM", raising=False)
    monkeypatch.setattr(yolo_runner, "is_ultralytics_available", lambda: False)
    project = await _make_project(client, "Missing runtime")
    response = await client.post(f"/projects/{project['id']}/training-runs", json={
        "name": "Real", "config_yaml": "epochs: 1",
    })
    assert response.status_code == 201, response.text
    run = await wait_for_run(client, response.json()["id"])
    assert run["execution_mode"] == "real"
    assert run["status"] == "failed"
    assert "Install Ultralytics" in run["error_message"]
    assert run["metrics_history"] == [] and run["checkpoint_path"] is None


async def test_registry_rechecks_artifact_and_preserves_current_production(client, db_session, tmp_path):
    project = await _make_project(client, "Promotion")
    checkpoint = tmp_path / "existing.pt"
    checkpoint.write_bytes(b"checkpoint fixture")
    current_run = await completed_run(db_session, project["id"], checkpoint)
    current = ModelVersion(project_id=project["id"], training_run_id=current_run.id, version=1, stage="Production")
    unknown = await completed_run(db_session, project["id"], checkpoint, "unknown")
    unknown_model = ModelVersion(project_id=project["id"], training_run_id=unknown.id, version=2, stage="Staging")
    db_session.add_all([current, unknown_model])
    await db_session.commit()

    url = f"/models/{unknown_model.id}/stage"
    response = await client.patch(url, json={"stage": "Production"})
    assert response.status_code == 409
    await db_session.refresh(current)
    assert current.stage == "Production"
    unknown.execution_mode = "real"
    checkpoint.write_bytes(b"VISION-STUDIO-FALLBACK-CHECKPOINT")
    await db_session.commit()
    response = await client.patch(url, json={"stage": "Production"})
    assert response.status_code == 409
    assert "simulated" in response.json()["detail"]


async def test_demo_is_explicit_and_cannot_contribute_production_inference(client, db_session):
    project = await _make_project(client, "Inference modes")
    media_id = (await _upload(client, project["id"], 1))[0]["id"]
    url = f"/media/{media_id}/infer"
    assert (await client.post(url)).status_code == 409
    response = await client.post(url, params={"demo_mode": True})
    assert response.status_code == 200
    result = response.json()
    assert result["execution_mode"] == "demo" and result["labeling_receipt"] is None
    assert result["detections"]
    assert (await db_session.scalars(select(InferenceLog))).all() == []
    label_url = f"/media/{media_id}/annotations/from-inference"
    assert (await client.post(label_url, json={"detections": result["detections"]})).status_code == 422
    assert (await client.post(label_url, json={"detections": result["detections"], "receipt": "invalid"})).status_code == 409
    assert (await db_session.scalars(select(Annotation))).all() == []


async def test_real_inference_receipt_only_saves_issued_predictions_for_the_same_image(
    client, db_session, tmp_path, monkeypatch,
):
    from apps.backend.src.modules.inference.application import prediction_service as inference

    project = await _make_project(client, "Receipt binding")
    first, second = [asset["id"] for asset in await _upload(client, project["id"], 2)]
    checkpoint = tmp_path / "real.pt"
    checkpoint.write_bytes(b"checkpoint loader fixture")
    run = await completed_run(db_session, project["id"], checkpoint)
    class_id = project["classes"][0]["id"]

    def detector(image, weights, classes, default, *, demo_mode):
        assert Path(image).is_file() and weights == str(checkpoint) and not demo_mode
        return [
            {"bbox": {"x": 1.25, "y": 2, "w": 14, "h": 15}, "confidence": 0.82, "class_id": class_id, "class_name": "car"},
            {"bbox": {"x": 20, "y": 20, "w": 10, "h": 10}, "confidence": 0.2, "class_id": class_id, "class_name": "car"},
        ], 4.5

    monkeypatch.setattr(inference, "run_image_inference", detector)
    response = await client.post(f"/media/{first}/infer", params={"training_run_id": run.id})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["execution_mode"] == "real"
    body = {"detections": result["detections"], "receipt": result["labeling_receipt"], "confidence": 0.5}
    assert (await client.post(f"/media/{second}/annotations/from-inference", json=body)).status_code == 409
    tampered = copy.deepcopy(body)
    tampered["detections"][0]["bbox"]["w"] = 1000
    assert (await client.post(f"/media/{first}/annotations/from-inference", json=tampered)).status_code == 409

    uploaded = await client.post(
        f"/projects/{project['id']}/infer/image", files={"file": ("upload.png", _png_bytes(), "image/png")},
    )
    assert uploaded.status_code == 200 and uploaded.json()["labeling_receipt"] is None

    saved = await client.post(f"/media/{first}/annotations/from-inference", json=body)
    assert saved.status_code == 200, saved.text
    assert len(saved.json()) == 1 and saved.json()[0]["bbox"]["x"] == 1.25
    assert saved.json()[0]["is_model_generated"] is True
    repeated = await client.post(f"/media/{first}/annotations/from-inference", json=body)
    assert repeated.json()[0]["id"] == saved.json()[0]["id"]
    assert len((await db_session.scalars(select(Annotation))).all()) == 1


def test_prediction_receipts_expire_and_are_bound_to_the_issuing_process(monkeypatch):
    monkeypatch.setattr(inference_service.time, "time", lambda: 10_000)
    receipt = inference_service.sign_predictions("media", [], issued=9_999)
    assert inference_service.verify_predictions("media", [], receipt)
    assert not inference_service.verify_predictions("media", [], inference_service.sign_predictions("media", [], issued=9000))
    assert not inference_service.verify_predictions("media", [], inference_service.sign_predictions("media", [], issued=10_001))
    monkeypatch.setattr(inference_service, "_RECEIPT_KEY", bytes(32))
    assert not inference_service.verify_predictions("media", [], receipt)


async def test_real_runner_requires_an_actual_checkpoint_after_training(tmp_path, monkeypatch):
    data = tmp_path / "data.yaml"
    data.write_text("path: /workspace")
    monkeypatch.setattr(yolo_runner, "CHECKPOINT_DIR", str(tmp_path))

    class FakeYOLO:
        def __init__(self, _):
            pass

        def add_callback(self, _, callback):
            self.callback = callback

        def train(self, **settings):
            trainer = SimpleNamespace(
                epoch=0, metrics={"metrics/mAP50(B)": 0.3}, tloss=(0.1, 0.2, 0.3),
                label_loss_items=lambda values: dict(zip(("train/box_loss", "train/cls_loss", "train/dfl_loss"), values)),
            )
            self.callback(trainer)
            trainer.metrics = {"metrics/mAP50(B)": 0.9}
            self.callback(trainer)
            assert settings["device"] == "cpu" and settings["data"] == str(data)

    monkeypatch.setitem(sys.modules, "ultralytics", SimpleNamespace(YOLO=FakeYOLO))
    points = []
    with pytest.raises(MLUnavailable, match="checkpoint could not be opened"):
        await yolo_runner.run_epochs(1, "run", {}, lambda: False, points.append, str(data))
    assert [point["map50"] for point in points] == [0.3]
    assert [point["cls_loss"] for point in points] == [0.2]
    assert not list(tmp_path.rglob("*.pt"))


def test_validated_export_publishes_runtime_artifact_and_preserves_it_on_failed_retry(tmp_path, monkeypatch):
    checkpoint = tmp_path / "model.pt"
    checkpoint.write_bytes(b"training weights")
    destination = tmp_path / "exports"
    monkeypatch.setattr(export_benchmark_service, "EXPORTS_DIR", destination)

    class FakeYOLO:
        def __init__(self, weight):
            self.weight = Path(weight)
            assert self.weight.read_bytes() == b"training weights"

        def export(self, **kwargs):
            artifact = self.weight.with_suffix(".onnx")
            artifact.write_bytes(b"exporter bytes")
            return str(artifact)

    def load(path, *, load_external_data):
        assert not load_external_data and Path(path).read_bytes() == b"exporter bytes"
        return SimpleNamespace(graph=SimpleNamespace(initializer=[]))

    checker = SimpleNamespace(check_model=lambda artifact: None)
    monkeypatch.setitem(sys.modules, "onnx", SimpleNamespace(load=load, checker=checker))
    monkeypatch.setitem(sys.modules, "ultralytics", SimpleNamespace(YOLO=FakeYOLO))
    result = export_benchmark_service.export_model(str(checkpoint), "model", "onnx")
    exported = Path(result["path"])
    assert exported.read_bytes() == b"exporter bytes"
    assert result["size_mb"] == exported.stat().st_size / (1024 * 1024)

    def reject(_):
        raise ValueError("invalid graph")

    monkeypatch.setattr(checker, "check_model", reject)
    with pytest.raises(MLUnavailable, match="failed validation"):
        export_benchmark_service.export_model(str(checkpoint), "model", "onnx")
    assert list(exported.parent.iterdir()) == [exported]
    assert exported.read_bytes() == b"exporter bytes"


async def test_benchmarks_keep_historical_rows_unverified_and_do_not_publish_fabricated_results(client, db_session):
    project = await _make_project(client, "Historical benchmarks")
    benchmark = BenchmarkResult(project_id=project["id"], format="onnx", latency_ms=42, map50=0.71)
    db_session.add(benchmark)
    await db_session.commit()
    url = f"/projects/{project['id']}/benchmark"
    assert (await client.post(url, json={"formats": ["onnx"]})).status_code == 409
    history = (await client.get(f"{url}s")).json()
    assert len(history) == 1 and history[0]["measurement_status"] == "unverified"


def test_existing_create_all_database_upgrades_idempotently_without_guessing_provenance(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    try:
        with engine.begin() as db:
            db.execute(text("CREATE TABLE training_runs (id TEXT PRIMARY KEY)"))
            db.execute(text("INSERT INTO training_runs VALUES ('old-run')"))
            ensure_training_execution_mode(db)
            ensure_training_execution_mode(db)
            assert [column["name"] for column in inspect(db).get_columns("training_runs")] == ["id", "execution_mode"]
            assert db.execute(text("SELECT execution_mode FROM training_runs WHERE id='old-run'")).scalar_one() == "unknown"
    finally:
        engine.dispose()


def test_sliced_inference_crops_actual_pixels_and_returns_image_coordinates(tmp_path, monkeypatch):
    from PIL import Image

    source = tmp_path / "two-tiles.png"
    image = Image.new("RGB", (256, 128), "red")
    image.paste("blue", (128, 0, 256, 128))
    image.save(source)
    seen = []

    def infer(crop, *_):
        seen.append((crop.size, crop.getpixel((0, 0))))
        if crop.size != (128, 128):
            return [], 0.0
        return [{"bbox": {"x": 2, "y": 3, "w": 10, "h": 11}, "class_name": "car", "confidence": 0.9}], 0.0

    monkeypatch.setattr(inference_service, "run_image_inference", infer)
    detections, _ = inference_service.run_sliced_inference(str(source), "checkpoint", {}, None, 128, 128, 0)
    assert seen == [((256, 128), (255, 0, 0)), ((128, 128), (255, 0, 0)), ((128, 128), (0, 0, 255))]
    assert [entry["bbox"] for entry in detections] == [
        {"x": 2, "y": 3, "w": 10, "h": 11}, {"x": 130, "y": 3, "w": 10, "h": 11},
    ]


def test_runtime_detections_preserve_exact_geometry_and_do_not_guess_class_ids(monkeypatch):
    class FakePrediction:
        names = {0: "car", 1: "other"}

        def __init__(self):
            self.boxes = [
                SimpleNamespace(xyxy=[SimpleNamespace(tolist=lambda: [1.25, 2, 2, 3])], conf=[0.9], cls=[0]),
                SimpleNamespace(xyxy=[SimpleNamespace(tolist=lambda: [4, 5, 8, 9])], conf=[0.8], cls=[1]),
                SimpleNamespace(xyxy=[SimpleNamespace(tolist=lambda: [4, 5, 4, 9])], conf=[0.8], cls=[0]),
            ]

    model = SimpleNamespace(predict=lambda *_args, **_kwargs: [FakePrediction()])
    monkeypatch.setattr(inference_service, "_load_yolo", lambda path: model)
    detections, _ = inference_service.run_image_inference("image.png", "checkpoint.pt", {"car-id": "car"}, "car-id")
    assert len(detections) == 2
    assert detections[0]["bbox"] == {"x": 1.25, "y": 2.0, "w": 0.75, "h": 1.0}
    assert [detection["class_id"] for detection in detections] == ["car-id", ""]
