"""Bounded stress baseline for a disposable loopback Uvicorn and SQLite instance."""

import asyncio
from collections import defaultdict
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import httpx
from PIL import Image
import pytest


@pytest.fixture
def api_origin(tmp_path):
    root = Path(__file__).resolve().parents[3]
    log_path = tmp_path / "uvicorn.log"
    env = {
        **os.environ,
        "PYTHONPATH": str(root),
        "DATABASE_URL": "sqlite+aiosqlite:///./catalog.db",
        "NO_ALBUMENTATIONS_UPDATE": "1",
        "VISIONSTUDIO_DESKTOP_SESSION": "",
    }
    with log_path.open("wb") as output:
        with subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "apps.backend.src.main:app",
             "--host", "127.0.0.1", "--port", "0", "--workers", "1"],
            cwd=tmp_path, env=env, stdout=output, stderr=subprocess.STDOUT,
        ) as backend:
            try:
                deadline = time.monotonic() + 30
                while backend.poll() is None and time.monotonic() < deadline:
                    match = re.search(r"Uvicorn running on (http://127\.0\.0\.1:\d+)", log_path.read_text())
                    if match:
                        yield match.group(1)
                        return
                    time.sleep(0.05)
                pytest.fail(f"Loopback API failed to start\n{log_path.read_text()[-4000:]}")
            finally:
                if backend.poll() is None:
                    backend.terminate()
                    try:
                        backend.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        backend.kill()


def media_batch(start, count):
    files = []
    for index in range(start, start + count):
        stream = BytesIO()
        Image.new("RGB", (160, 120), (index, 40, 80)).save(stream, format="PNG")
        files.append(("files", (f"stress-{index:03}.png", stream.getvalue(), "image/png")))
    return files


def summarize(values):
    ordered = sorted(values)
    return {
        "samples": len(values),
        "p50_ms": round(ordered[math.ceil(len(ordered) * 0.50) - 1], 1),
        "p95_ms": round(ordered[math.ceil(len(ordered) * 0.95) - 1], 1),
        "max_ms": round(ordered[-1], 1),
    }


@pytest.mark.asyncio
async def test_live_catalog_under_concurrent_reads_and_writes(api_origin):
    async with httpx.AsyncClient(
        base_url=api_origin, timeout=10, limits=httpx.Limits(max_connections=20), trust_env=False,
    ) as client:
        async def request(method, path, status=200, **kwargs):
            response = await client.request(method, path, **kwargs)
            assert response.status_code == status, f"{method} {path}: {response.status_code} {response.text[:500]}"
            return response

        started = await request("POST", "/projects", status=201, json={
            "name": "Loopback API stress", "task_type": "detection", "classes": [{"name": "Square"}],
        })
        project = started.json()
        root = f"/projects/{project['id']}"
        class_id = project["classes"][0]["id"]
        asset_ids = []
        for start in range(0, 96, 24):
            upload = await request("POST", f"{root}/media", files=media_batch(start, 24))
            assert len(upload.json()["media_assets"]) == 24
            asset_ids.extend(row["id"] for row in upload.json()["media_assets"])
        assert len(set(asset_ids)) == 96

        def box(x, annotation_id=None):
            geometry = {"x": x, "y": 5, "w": 10, "h": 10}
            annotation = {
                "annotation_type": "box", "project_class_id": class_id,
                "coordinates": geometry, "bbox": geometry, "area": 100,
            }
            if annotation_id is not None:
                annotation["id"] = annotation_id
            return annotation

        job = await request("POST", f"{root}/training-runs", status=201, json={
            "name": "Concurrent demo job", "config_yaml": "epochs: 80", "demo_mode": True,
        })
        job_path = f"/training-runs/{job.json()['id']}"
        async with asyncio.timeout(5):
            while (await request("GET", job_path)).json()["status"] != "running":
                await asyncio.sleep(0.05)
        reports = []

        for concurrency in (1, 4, 8, 16):
            timings = defaultdict(list)

            async def timed(label, method, path, **kwargs):
                before = time.perf_counter()
                result = await request(method, path, **kwargs)
                timings[label].append(1000 * (time.perf_counter() - before))
                return result

            async def worker(index):
                path = f"/media/{asset_ids[index]}/annotations"
                for step in range(8):
                    current = await timed("annotation_read", "GET", path)
                    existing = current.json()
                    annotation_id = existing[0]["id"] if existing else None
                    x = 10 + step
                    saved = await timed(
                        "annotation_save", "POST", path, json=[box(x, annotation_id)],
                        headers={"If-Match": current.headers["ETag"]},
                    )
                    [row] = saved.json()
                    assert row["bbox"]["x"] == x
                    if annotation_id:
                        assert row["id"] == annotation_id

                    if step % 2:
                        await timed("thumbnail_read", "GET", f"/media/{asset_ids[index + 16]}/thumbnail")
                    else:
                        listing = await timed("media_list", "GET", f"{root}/media")
                        assert len(listing.json()) == 96

            start = time.perf_counter()
            async with asyncio.TaskGroup() as group:
                for worker_id in range(concurrency):
                    group.create_task(worker(worker_id))
            elapsed_s = time.perf_counter() - start
            counts = sum(len(values) for values in timings.values())
            reports.append({
                "concurrency": concurrency, "requests": counts,
                "requests_per_second": round(counts / elapsed_s, 1),
                "operations": {label: summarize(values) for label, values in timings.items()},
            })

        async def race(asset_id):
            path = f"/media/{asset_id}/annotations"
            revision = (await request("GET", path)).headers["ETag"]
            candidates = range(30, 38)
            contenders = await asyncio.gather(*(
                client.post(path, json=[box(x)], headers={"If-Match": revision}) for x in candidates
            ))
            assert sorted(reply.status_code for reply in contenders) == [200] + [412] * 7
            winner = next(reply for reply in contenders if reply.status_code == 200)
            persisted = await request("GET", path)
            assert persisted.headers["ETag"] == winner.headers["ETag"]
            assert persisted.json() == winner.json()

        for asset_id in asset_ids[-3:]:
            await race(asset_id)

        for asset_id in asset_ids[:16]:
            [persisted] = (await request("GET", f"/media/{asset_id}/annotations")).json()
            assert persisted["bbox"]["x"] == 17

        snapshot = await request("POST", f"{root}/dataset-versions", status=201, json={
            "train_ratio": 0.6, "holdout_ratio": 0.2,
        })
        manifest = (await request("GET", f"/dataset-versions/{snapshot.json()['id']}/manifest")).json()["manifest"]
        assert {image["split"] for image in manifest["images"]} == {"train", "val", "holdout"}
        frozen_ids = {image["id"]: image["media_id"] for image in manifest["images"]}
        assert len(frozen_ids) == 96
        assert set(frozen_ids.values()) == set(asset_ids)
        assert len(manifest["annotations"]) == 19
        assert {frozen_ids[annotation["image_id"]] for annotation in manifest["annotations"]} == {
            *asset_ids[:16], *asset_ids[-3:],
        }
        assert all(re.fullmatch(r"[0-9a-f]{64}", image["sha256"]) for image in manifest["images"])

        async with asyncio.timeout(30):
            while True:
                run = (await request("GET", job_path)).json()
                if run["status"] in {"completed", "failed", "cancelled"}:
                    break
                await asyncio.sleep(0.25)
        assert run["status"] == "completed", run.get("error_message")
        assert [row["epoch"] for row in run["metrics_history"]] == list(range(1, 81))
        print(json.dumps({
            "api_waves": reports, "stale_save_conflicts": 21,
            "snapshot_images": len(manifest["images"]), "demo_epochs": len(run["metrics_history"]),
        }))
