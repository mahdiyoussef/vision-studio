from pathlib import Path
from threading import Thread
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import time

import cv2
import numpy as np
from sqlalchemy import select

from apps.backend.src.shared.models import InferenceLog, MediaAsset
from apps.backend.src.modules.inference.interface import inference_jobs_router as inference_jobs
from test_coco_import import upload
from test_ml_execution import completed_run
from test_studio_features import _make_project


async def create_project(client, tmp_path, monkeypatch, title):
    monkeypatch.setattr(inference_jobs, "STORAGE", tmp_path / "jobs")
    project_id = (await _make_project(client, title))["id"]
    return project_id, f"/projects/{project_id}/inference-jobs"


async def step(client, url, cursor):
    return await client.post(f"{url}/step", json={"cursor": cursor})


async def test_image_batch_resumes_from_saved_cursor_and_skips_tampered_image(client, db_session, tmp_path, monkeypatch):
    project_id, path = await create_project(client, tmp_path, monkeypatch, "Image batch")
    first, second = await upload(client, project_id, "first.png", "second.png")
    request = {"media_ids": [first["id"], second["id"]], "demo_mode": True}
    created = await client.post(f"{path}/images", json=request)
    assert created.status_code == 201, created.text
    job = created.json()
    url = f"{path}/{job['id']}"
    result = (await step(client, url, 0)).json()
    assert result["cursor"] == 1 and result["results"][0]["media_id"] == first["id"]
    assert result["execution_mode"] == "demo" and result["results"][0]["detections"]
    assert (await step(client, url, 0)).json() == result
    await db_session.close()
    assert (await client.get(url)).json() == result
    original = await db_session.get(MediaAsset, first["id"])
    image_bytes = Path(original.file_path).read_bytes()
    Path(original.file_path).write_bytes(b"later edit")
    assert (await client.get(f"{url}/frames/0")).content == image_bytes
    selected = await db_session.get(MediaAsset, second["id"])
    Path(selected.file_path).write_bytes(b"changed image")
    updated = await step(client, url, 1)
    assert updated.status_code == 200, updated.text
    completed = updated.json()
    assert completed["cursor"] == completed["total"] == 2
    assert "changed" in completed["results"][1]["error"]
    assert (await client.get(path)).json()[0]["cursor"] == 2
    assert (await db_session.scalars(select(InferenceLog))).all() == []
    other = (await _make_project(client, "Other project"))["id"]
    assert (await client.get(f"/projects/{other}/inference-jobs/{job['id']}")).status_code == 404


async def test_real_job_pins_checkpoint_before_advancing(client, db_session, tmp_path, monkeypatch):
    project_id, path = await create_project(client, tmp_path, monkeypatch, "Pinned checkpoint")
    media, = await upload(client, project_id, "detector.png")
    checkpoint = tmp_path / "weights.pt"
    checkpoint.write_bytes(b"original")
    await completed_run(db_session, project_id, checkpoint)
    created = await client.post(f"{path}/images", json={"media_ids": [media["id"]]})
    assert created.status_code == 201, created.text
    url = f"{path}/{created.json()['id']}"
    checkpoint.write_bytes(b"replaced")
    blocked = await step(client, url, 0)
    assert blocked.status_code == 409 and "changed" in blocked.json()["detail"]
    assert (await client.get(url)).json()["cursor"] == 0


async def test_video_job_decodes_real_frames_and_resumes_after_reopen(client, db_session, tmp_path, monkeypatch):
    project_id, path = await create_project(client, tmp_path, monkeypatch, "Video batch")
    source = tmp_path / "samples.avi"
    writer = cv2.VideoWriter(str(source), cv2.VideoWriter_fourcc(*"MJPG"), 2, (64, 64))
    assert writer.isOpened()
    for i in range(5):
        writer.write(np.full((64, 64, 3), i * 50, dtype=np.uint8))
    writer.release()
    preview = await client.post(f"{path}/video", files={"file": ("samples.avi", source.read_bytes(), "video/x-msvideo")},
                                data={"demo_mode": "true", "every_seconds": "1"})
    assert preview.status_code == 201, preview.text
    job = preview.json()
    assert job["total"] == 3
    url = f"{path}/{job['id']}"
    assert (await step(client, url, 0)).json()["cursor"] == 1
    await db_session.close()
    resumed = (await client.get(url)).json()
    assert resumed["cursor"] == 1 and resumed["results"][0]["timestamp_seconds"] == 0
    assert (await step(client, url, 1)).json()["cursor"] == 2
    last = (await step(client, url, 2)).json()
    assert [row["timestamp_seconds"] for row in last["results"]] == [0, 1, 2]
    for index, intensity in enumerate([0, 100, 200]):
        stored = await client.get(f"{url}/frames/{index}")
        assert stored.status_code == 200 and stored.headers["content-type"] == "image/jpeg"
        image = cv2.imdecode(np.frombuffer(stored.content, dtype=np.uint8), cv2.IMREAD_COLOR)
        assert abs(float(image.mean()) - intensity) <= 3
        assert "frame" not in last["results"][index]


async def test_camera_job_retries_unavailable_stream_and_uses_real_captures(client, tmp_path, monkeypatch):
    project_id, path = await create_project(client, tmp_path, monkeypatch, "Camera frames")
    jpeg = cv2.imencode(".jpg", np.full((64, 64, 3), 116, dtype=np.uint8))[1].tobytes()
    online = False

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if not online:
                self.send_error(503)
                return
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.end_headers()
            for _ in range(8):
                header = b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(jpeg)).encode() + b"\r\n\r\n"
                try:
                    self.wfile.write(header + jpeg + b"\r\n")
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    break
                time.sleep(0.01)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            camera = await client.post(f"/projects/{project_id}/cameras", json={
                "name": "Test stream", "rtsp_url": f"http://127.0.0.1:{server.server_port}/stream",
            })
            assert camera.status_code == 201, camera.text
            job = await client.post(f"{path}/camera", json={"camera_id": camera.json()["id"], "frames": 2, "demo_mode": True})
            assert job.status_code == 201, job.text
            url = f"{path}/{job.json()['id']}"
            assert (await step(client, url, 0)).status_code == 503
            assert (await client.get(url)).json()["cursor"] == 0
            online = True
            first = await step(client, url, 0)
            assert first.status_code == 200, first.text
            assert first.json()["results"][0]["captured_at"]
            second = (await step(client, url, 1)).json()
            assert second["cursor"] == 2
            capture = await client.get(f"{url}/frames/1")
            saved = cv2.imdecode(np.frombuffer(capture.content, dtype=np.uint8), cv2.IMREAD_COLOR)
            assert abs(float(saved.mean()) - 116) <= 2
        finally:
            server.shutdown()
            worker.join(timeout=2)
