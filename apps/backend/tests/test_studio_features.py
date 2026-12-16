import asyncio
import io
import pytest
from httpx import AsyncClient
from PIL import Image


async def _make_project(client: AsyncClient, name="Studio Seven"):
    r = await client.post("/projects", json={
        "name": name, "task_type": "detection",
        "classes": [{"name": "car"}, {"name": "ped"}],
    })
    assert r.status_code == 201, r.text
    return r.json()


def _png_bytes(color=(200, 30, 30), size=(160, 120)):
    img = Image.new("RGB", size, color=color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf.read()


async def _upload(client: AsyncClient, project_id: str, n=3):
    files = [("files", (f"img{i}.png", _png_bytes(), "image/png")) for i in range(n)]
    r = await client.post(f"/projects/{project_id}/media", files=files)
    assert r.status_code == 200, r.text
    return r.json()["media_assets"]


@pytest.mark.asyncio
async def test_dataset_snapshot_idempotent_and_manifest(client: AsyncClient):
    proj = await _make_project(client, "Snap Proj")
    await _upload(client, proj["id"], 2)
    r1 = await client.post(f"/projects/{proj['id']}/dataset-versions", json={"description": "v1"})
    assert r1.status_code == 201, r1.text
    v1 = r1.json()
    assert v1["version"] == 1 and len(v1["sha256"]) == 64
    r2 = await client.post(f"/projects/{proj['id']}/dataset-versions", json={"description": "v1-dup"})
    assert r2.json()["id"] == v1["id"]  # same hash -> idempotent
    m = await client.get(f"/dataset-versions/{v1['id']}/manifest")
    assert m.status_code == 200 and "manifest" in m.json()


@pytest.mark.asyncio
async def test_dataset_snapshot_persists_holdout_and_rejects_small_group_sets(client: AsyncClient):
    project = await _make_project(client, "Holdout snapshot")
    files = [
        ("files", (f"sequence-{index}.png", _png_bytes((index * 30, 20, 10)), "image/png"))
        for index in range(6)
    ]
    uploaded = await client.post(f"/projects/{project['id']}/media", files=files)
    assert uploaded.status_code == 200, uploaded.text

    created = await client.post(
        f"/projects/{project['id']}/dataset-versions",
        json={"train_ratio": 0.8, "holdout_ratio": 0.1},
    )
    assert created.status_code == 201, created.text
    version = created.json()
    assert version["holdout_ratio"] == pytest.approx(0.1)
    manifest_response = await client.get(f"/dataset-versions/{version['id']}/manifest")
    splits = {image["split"] for image in manifest_response.json()["manifest"]["images"]}
    assert splits == {"train", "val", "holdout"}

    invalid_ratios = await client.post(
        f"/projects/{project['id']}/dataset-versions",
        json={"train_ratio": 0.9, "holdout_ratio": 0.1},
    )
    assert invalid_ratios.status_code == 422

    small_project = await _make_project(client, "Too few groups")
    await _upload(client, small_project["id"], 2)
    insufficient = await client.post(
        f"/projects/{small_project['id']}/dataset-versions",
        json={"holdout_ratio": 0.1},
    )
    assert insufficient.status_code == 422
    assert "three distinct capture groups" in insufficient.text
    versions = await client.get(f"/projects/{small_project['id']}/dataset-versions")
    assert versions.json() == []


@pytest.mark.asyncio
async def test_demo_training_with_dataset_version_creates_no_checkpoint(client: AsyncClient):
    proj = await _make_project(client, "TrainV Proj")
    await _upload(client, proj["id"], 2)
    v = (await client.post(f"/projects/{proj['id']}/dataset-versions", json={})).json()
    r = await client.post(f"/projects/{proj['id']}/training-runs", json={
        "name": "run-ds", "model_variant": "yolov8n.pt",
        "dataset_version_id": v["id"], "config_yaml": "epochs: 2\nbatch: 4\n", "demo_mode": True,
    })
    assert r.status_code == 201, r.text
    assert r.json()["dataset_version_id"] == v["id"]
    await asyncio.sleep(2.5)
    run = (await client.get(f"/training-runs/{r.json()['id']}")).json()
    assert run["status"] == "completed"
    assert run["execution_mode"] == "demo" and run["checkpoint_path"] is None
    assert len(run["metrics_history"]) == 2
    rejected = await client.post(f"/projects/{proj['id']}/models", json={"training_run_id": run["id"]})
    assert rejected.status_code == 409


@pytest.mark.asyncio
async def test_compare_and_registry_refuses_unmeasured_promotion(client: AsyncClient, db_session, tmp_path):
    from apps.backend.src.shared.models import TrainingRun
    proj = await _make_project(client, "Reg Proj")
    await _upload(client, proj["id"], 1)
    ids = []
    for i, lr in enumerate([0.01, 0.05]):
        checkpoint = tmp_path / f"run-{i}.pt"
        checkpoint.write_bytes(b"fixture for testing registry state transitions")
        run = TrainingRun(
            project_id=proj["id"], name=f"run-{i}", config_yaml=f"epochs: 1\nlr0: {lr}",
            status="completed", execution_mode="real", checkpoint_path=str(checkpoint),
        )
        db_session.add(run)
        await db_session.flush()
        ids.append(run.id)
    await db_session.commit()
    cmp = await client.get(f"/training-runs-compare?ids={ids[0]},{ids[1]}")
    assert cmp.status_code == 200, cmp.text
    assert "lr0" in cmp.json()["param_keys"]
    m1 = (await client.post(f"/projects/{proj['id']}/models", json={"training_run_id": ids[0]})).json()
    m2 = (await client.post(f"/projects/{proj['id']}/models", json={"training_run_id": ids[1]})).json()
    await client.patch(f"/models/{m1['id']}/stage", json={"stage": "Staging"})
    unmeasured = await client.patch(f"/models/{m1['id']}/stage", json={"stage": "Production"})
    assert unmeasured.status_code == 409
    bad = await client.patch(f"/models/{m2['id']}/stage", json={"stage": "Production"})
    assert bad.status_code == 400  # must stage first
    models = (await client.get(f"/projects/{proj['id']}/models")).json()
    assert {m["id"]: m["stage"] for m in models} == {m1["id"]: "Staging", m2["id"]: None}


@pytest.mark.asyncio
async def test_autolabel_health_inference_export_benchmark(client: AsyncClient, monkeypatch):
    monkeypatch.setenv("VISION_STUDIO_FORCE_SIM", "1")
    proj = await _make_project(client, "Loop Proj")
    assets = await _upload(client, proj["id"], 2)
    mid = assets[0]["id"]
    cls_id = proj["classes"][0]["id"]

    al = await client.post(f"/media/{mid}/auto-label", json={"confidence": 0.3})
    assert al.status_code == 503
    ap = await client.post(f"/media/{mid}/auto-label/apply", json={"confidence": 0.3})
    assert ap.status_code == 503

    sm = await client.post("/media/smart-mask", json={
        "media_id": mid, "click_x": 60, "click_y": 50, "target_class_id": cls_id})
    assert sm.status_code == 200

    h = await client.get(f"/projects/{proj['id']}/health")
    assert h.status_code == 200
    assert "class_distribution" in h.json() and "heatmap" in h.json()

    inf = await client.post(f"/media/{mid}/infer", params={"demo_mode": True})
    assert inf.status_code == 200 and inf.json()["execution_mode"] == "demo"
    assert inf.json()["labeling_receipt"] is None

    back = await client.post(f"/media/{mid}/annotations/from-inference", json={
        "detections": inf.json()["detections"], "confidence": 0.05, "receipt": "fabricated"})
    assert back.status_code == 409

    ex = await client.post(f"/projects/{proj['id']}/exports", json={"formats": ["onnx"]})
    assert ex.status_code == 409
    bench = await client.post(f"/projects/{proj['id']}/benchmark", json={"formats": ["onnx"]})
    assert bench.status_code == 409

    blist = await client.get(f"/projects/{proj['id']}/benchmarks")
    assert blist.json() == []

    key = (await client.post("/api-keys", json={"name": "k1"})).json()
    assert key["raw_key"].startswith("vs_")

    # augmentation preview with real media_id
    pv = await client.post("/augmentation-recipes/preview", json={
        "media_id": mid, "pipeline_spec": [{"name": "HorizontalFlip", "params": {"p": 1.0}}]})
    assert pv.status_code == 200
