import asyncio
import io
import os
import pytest
from httpx import AsyncClient
from PIL import Image
import services.api.services.training_service as training_service

os.environ["VISION_STUDIO_FORCE_SIM"] = "1"


@pytest.fixture(autouse=True)
def _patch_training_session_factory(db_session):
    """Background training jobs must use the test DB, not the file DB."""
    from sqlalchemy.ext.asyncio import async_sessionmaker
    factory = async_sessionmaker(bind=db_session.bind, expire_on_commit=False)
    orig = training_service.async_session_maker
    training_service.async_session_maker = factory
    yield
    training_service.async_session_maker = orig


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
async def test_training_with_dataset_version_and_checkpoint_exists(client: AsyncClient):
    proj = await _make_project(client, "TrainV Proj")
    await _upload(client, proj["id"], 2)
    v = (await client.post(f"/projects/{proj['id']}/dataset-versions", json={})).json()
    r = await client.post(f"/projects/{proj['id']}/training-runs", json={
        "name": "run-ds", "model_variant": "yolov8n.pt",
        "dataset_version_id": v["id"], "config_yaml": "epochs: 2\nbatch: 4\n",
    })
    assert r.status_code == 201, r.text
    assert r.json()["dataset_version_id"] == v["id"]
    await asyncio.sleep(2.5)
    run = (await client.get(f"/training-runs/{r.json()['id']}")).json()
    assert run["status"] == "completed"
    assert run["checkpoint_path"] and os.path.exists(run["checkpoint_path"])


@pytest.mark.asyncio
async def test_compare_and_registry_single_production(client: AsyncClient):
    proj = await _make_project(client, "Reg Proj")
    await _upload(client, proj["id"], 1)
    ids = []
    for i, lr in enumerate([0.01, 0.05]):
        r = await client.post(f"/projects/{proj['id']}/training-runs", json={
            "name": f"run-{i}", "model_variant": "yolov8n.pt",
            "config_yaml": f"epochs: 1\nbatch: 4\nlr0: {lr}\n"})
        ids.append(r.json()["id"])
    await asyncio.sleep(2.0)
    cmp = await client.get(f"/training-runs-compare?ids={ids[0]},{ids[1]}")
    assert cmp.status_code == 200, cmp.text
    assert "lr0" in cmp.json()["param_keys"]
    m1 = (await client.post(f"/projects/{proj['id']}/models", json={"training_run_id": ids[0]})).json()
    m2 = (await client.post(f"/projects/{proj['id']}/models", json={"training_run_id": ids[1]})).json()
    await client.patch(f"/models/{m1['id']}/stage", json={"stage": "Staging"})
    await client.patch(f"/models/{m1['id']}/stage", json={"stage": "Production"})
    bad = await client.patch(f"/models/{m2['id']}/stage", json={"stage": "Production"})
    assert bad.status_code == 400  # must stage first
    await client.patch(f"/models/{m2['id']}/stage", json={"stage": "Staging"})
    await client.patch(f"/models/{m2['id']}/stage", json={"stage": "Production"})
    models = (await client.get(f"/projects/{proj['id']}/models")).json()
    prod = [m for m in models if m["stage"] == "Production"]
    assert len(prod) == 1 and prod[0]["id"] == m2["id"]


@pytest.mark.asyncio
async def test_autolabel_health_inference_export_benchmark(client: AsyncClient):
    proj = await _make_project(client, "Loop Proj")
    assets = await _upload(client, proj["id"], 2)
    mid = assets[0]["id"]
    cls_id = proj["classes"][0]["id"]

    al = await client.post(f"/media/{mid}/auto-label", json={"confidence": 0.3})
    assert al.status_code == 200 and len(al.json()) >= 1
    ap = await client.post(f"/media/{mid}/auto-label/apply", json={"confidence": 0.3})
    assert len(ap.json()) >= 1

    sm = await client.post("/media/smart-mask", json={
        "media_id": mid, "click_x": 60, "click_y": 50, "target_class_id": cls_id})
    assert sm.status_code == 200

    h = await client.get(f"/projects/{proj['id']}/health")
    assert h.status_code == 200
    assert "class_distribution" in h.json() and "heatmap" in h.json()

    inf = await client.post(f"/media/{mid}/infer", params={})
    assert inf.status_code == 200 and "detections" in inf.json()

    back = await client.post(f"/media/{mid}/annotations/from-inference", json={
        "detections": inf.json()["detections"], "confidence": 0.05})
    assert back.status_code == 200

    ex = await client.post(f"/projects/{proj['id']}/exports", json={"formats": ["onnx", "openvino"]})
    assert ex.status_code == 200 and len(ex.json()) == 2

    bench = await client.post(f"/projects/{proj['id']}/benchmark", json={"formats": ["onnx"]})
    assert bench.status_code == 200
    b = bench.json()[0]
    assert b["size_mb"] > 0 and b["latency_ms"] > 0 and b["map50"] > 0

    blist = await client.get(f"/projects/{proj['id']}/benchmarks")
    assert len(blist.json()) >= 1

    key = (await client.post("/api-keys", json={"name": "k1"})).json()
    assert key["raw_key"].startswith("vs_")

    # augmentation preview with real media_id
    pv = await client.post("/augmentation-recipes/preview", json={
        "media_id": mid, "pipeline_spec": [{"name": "HorizontalFlip", "params": {"p": 1.0}}]})
    assert pv.status_code == 200
