"""Opt-in acceptance check with actual Ultralytics and ONNX CPU packages."""

import asyncio
from io import BytesIO
import os
from pathlib import Path

import pytest
from PIL import Image, ImageDraw


@pytest.mark.skipif(os.getenv("VISIONSTUDIO_TEST_REAL_CPU") != "1", reason="requires the optional CPU ML runtime")
async def test_cpu_training_inference_export_evaluation_and_promotion(client, monkeypatch):
    import numpy as np
    import onnx
    import onnxruntime
    import torch
    from ultralytics import YOLO

    torch.set_num_threads(2)
    monkeypatch.delenv("VISION_STUDIO_FORCE_SIM", raising=False)
    response = await client.post("/projects", json={
        "name": "CPU round trip", "task_type": "detection", "classes": [{"name": "square"}],
    })
    assert response.status_code == 201, response.text
    project = response.json()
    root = f"/projects/{project['id']}"
    files, positions = [], []
    for index in range(6):
        left, top = 5 + index * 3, 9 + index
        image = Image.new("RGB", (80, 64), (20, 20 + index * 2, 30))
        ImageDraw.Draw(image).rectangle((left, top, left + 17, top + 17), fill=(230, 240, 250))
        content = BytesIO()
        image.save(content, "PNG")
        files.append(("files", (f"square-{index}.png", content.getvalue(), "image/png")))
        positions.append((left, top))
    upload = await client.post(f"{root}/media", files=files)
    assert upload.status_code == 200, upload.text
    assets = upload.json()["media_assets"]
    assert len(assets) == len(files)
    for asset in assets:
        index = int(Path(asset["filename"]).stem.rsplit("-", 1)[-1])
        x, y = positions[index]
        geometry = {"x": x, "y": y, "w": 18, "h": 18}
        saved = await client.post(f"/media/{asset['id']}/annotations", json=[{
            "project_class_id": project["classes"][0]["id"], "annotation_type": "box",
            "coordinates": geometry, "bbox": geometry, "area": 324,
        }])
        assert saved.status_code == 200, saved.text

    queued = await client.post(f"{root}/training-runs", json={
        "name": "One CPU epoch",
        "model_variant": "yolov8n.yaml",
        "config_yaml": "epochs: 1\nimgsz: 64\nbatch: 2\nworkers: 0\nseed: 123\ndevice: cpu",
    })
    assert queued.status_code == 201, queued.text
    run_id = queued.json()["id"]

    async def terminal_run():
        while True:
            result = await client.get(f"/training-runs/{run_id}")
            assert result.status_code == 200, result.text
            run = result.json()
            if run["status"] in {"completed", "failed", "cancelled"}:
                return run
            await asyncio.sleep(0.25)

    trained = await asyncio.wait_for(terminal_run(), timeout=120)
    assert trained["status"] == "completed", trained["error_message"]
    assert trained["execution_mode"] == "real" and trained["device"] == "cpu"
    assert len(trained["metrics_history"]) == 1 and Path(trained["checkpoint_path"]).is_file()
    assert trained["metrics_history"][0]["cls_loss"] > 0
    assert trained["dataset_version_id"]

    inference = await client.post(f"/media/{assets[0]['id']}/infer")
    assert inference.status_code == 200, inference.text
    assert inference.json()["execution_mode"] == "real"
    jobs = f"{root}/inference-jobs"
    queued_job = await client.post(f"{jobs}/images", json={"media_ids": [asset["id"] for asset in assets[:2]]})
    assert queued_job.status_code == 201, queued_job.text
    job = queued_job.json()
    assert job["training_run_id"] == run_id and job["execution_mode"] == "real"
    for cursor in (0, 1):
        evaluated = await client.post(f"{jobs}/{job['id']}/step", json={"cursor": cursor})
        assert evaluated.status_code == 200, evaluated.text
        assert evaluated.json()["cursor"] == cursor + 1
        assert evaluated.json()["results"][cursor]["has_frame"] is True

    exported = await client.post(f"{root}/exports", params={"training_run_id": run_id}, json={"formats": ["onnx"]})
    assert exported.status_code == 200, exported.text
    artifact = exported.json()[0]["path"]
    onnx.checker.check_model(onnx.load(artifact))
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 2
    runtime = onnxruntime.InferenceSession(artifact, sess_options=options, providers=["CPUExecutionProvider"])
    with Image.open(assets[0]["file_path"]) as image:
        pixels = np.asarray(image.convert("RGB").resize((640, 640)), dtype=np.float32)
    input_tensor = np.ascontiguousarray(pixels.transpose(2, 0, 1)[None] / 255)
    onnx_predictions = runtime.run(None, {runtime.get_inputs()[0].name: input_tensor})[0]
    detector = YOLO(trained["checkpoint_path"]).model.float().eval().fuse()
    with torch.inference_mode():
        checkpoint_predictions = detector(torch.from_numpy(input_tensor))[0].numpy()
    np.testing.assert_allclose(onnx_predictions, checkpoint_predictions, rtol=1e-3, atol=1e-3)

    benchmark = await client.post(f"{root}/benchmark", params={"training_run_id": run_id}, json={"formats": ["onnx"]})
    assert benchmark.status_code == 200, benchmark.text
    measurement = benchmark.json()[0]
    assert measurement["measurement_status"] == "measured" and measurement["validation_images"] == 2
    assert measurement["runtime"].endswith("(CPU)") and measurement["latency_ms"] > 0
    assert 0 <= measurement["map50_95"] <= measurement["map50"] <= 1
    matrix = await client.get(f"/training-runs/{run_id}/metrics/confusion-matrix")
    assert matrix.status_code == 200 and matrix.json()["classes"] == ["square"]

    registered = await client.post(f"{root}/models", json={"training_run_id": run_id})
    assert registered.status_code == 201, registered.text
    model_id = registered.json()["id"]
    staged = await client.patch(f"/models/{model_id}/stage", json={"stage": "Staging"})
    assert staged.status_code == 200, staged.text
    promoted = await client.patch(f"/models/{model_id}/stage", json={"stage": "Production"})
    assert promoted.status_code == 200, promoted.text
    card = await client.get(f"/models/{model_id}/card")
    assert card.status_code == 200, card.text
    assert card.json()["history"][0]["evaluation_id"] == measurement["id"]
