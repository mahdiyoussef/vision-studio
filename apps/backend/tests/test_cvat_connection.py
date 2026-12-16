import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from apps.backend.src.modules.labeling.infrastructure.cvat_client import CvatError, cvat_base_url


@pytest.fixture
def cvat_server():
    paths = []
    annotations = {
        "version": 4, "tags": [], "tracks": [],
        "shapes": [
            {"frame": 0, "type": "rectangle", "points": [20, 15, 10, 5], "label_id": 7},
            {"frame": 0, "type": "polygon", "points": [1, 1, 5, 1, 1, 5], "label_id": 7},
            {"frame": 1, "type": "rectangle", "points": [1, 1, 3, 3], "rotation": 10, "label_id": 7},
        ],
    }
    data = {
        "/cvat/api/server/about": {"version": "2.82.0"},
        "/cvat/api/users/self": {"username": "qa"},
        "/cvat/api/tasks/5": {"name": "Image fixture", "mode": "annotation", "dimension": "2d"},
        "/cvat/api/tasks/5/data/meta": {"frames": [
            {"name": "folder/frame.png", "width": 40, "height": 30},
            {"name": "other.png", "width": 40, "height": 30},
        ]},
        "/cvat/api/tasks/5/annotations/": annotations,
        "/cvat/api/labels?task_id=5&page=1&page_size=100&sort=id": {
            "results": [{"id": 7, "name": "Object"}], "next": "https://not-followed.invalid",
        },
        "/cvat/api/labels?task_id=5&page=2&page_size=100&sort=id": {"results": [], "next": None},
        "/cvat/api/jobs?task_id=5&page=1&page_size=100&sort=id": {
            "results": [{"id": 9, "state": "in progress"}], "next": None,
        },
    }

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            paths.append(self.path)
            if self.headers.get("Authorization") != "Bearer test-token":
                self.send_error(401)
                return
            body = data.get(self.path)
            if body is None:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/cvat", annotations, paths
        finally:
            server.shutdown()
            worker.join()


@pytest.mark.parametrize("url", [
    "http://cvat.example.net", "file:///tmp/cvat", "https://name:pass@host.test", "https://host.test?token=test",
])
def test_cvat_validates_destination(url):
    with pytest.raises(CvatError):
        cvat_base_url(url)


async def test_reads_cvat_task_shapes_and_rejects_a_stale_remote_revision(client, cvat_server):
    server, annotations, paths = cvat_server
    project = (await client.post("/projects", json={
        "name": "CVAT Test", "task_type": "detection", "classes": [{"name": "Object"}],
    })).json()
    endpoint = f"/projects/{project['id']}/cvat"
    credentials = {"server": server, "token": "test-token", "task_id": 5}
    response = await client.post(f"{endpoint}/task", json=credentials)
    assert response.status_code == 200, response.text
    task = response.json()
    assert task["jobs"] == [{"id": 9, "state": "in progress"}]
    assert task["labels"] == [{"id": 7, "name": "Object"}]
    first, second = task["frames"]
    assert first["frame"] == 0 and first["name"] == "frame.png"
    assert first["shapes"][0]["bbox"] == {"x": 10, "y": 5, "w": 10, "h": 10}
    assert first["shapes"][1]["area"] == 8
    assert second["unsupported"] == 1
    assert not any(path.startswith("https://") for path in paths)
    assert "test-token" not in response.text
    preview = {**credentials, "revision": task["revision"]}
    assert (await client.post(f"{endpoint}/check-revision", json=preview)).is_success
    annotations["version"] += 1
    assert (await client.post(f"{endpoint}/check-revision", json=preview)).status_code == 409
    denied = await client.post(f"{endpoint}/task", json={**credentials, "token": "wrong-token"})
    assert denied.status_code == 422 and "wrong-token" not in denied.text
