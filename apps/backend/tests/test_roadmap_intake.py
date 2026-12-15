import hashlib
import json
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import cv2
import numpy as np
from PIL import Image

from apps.backend.src.modules.media.interface import imports_router as imports
from apps.backend.tests.test_studio_features import _make_project, _png_bytes


async def test_recipe_id_round_trip_and_task_validation(client):
    base = {"name": "Recipe project", "task_type": "segmentation", "classes": [{"name": "Roof"}]}
    invalid = await client.post("/projects", json={**base, "recipe_id": "aerial"})
    assert invalid.status_code == 422
    assert "task type" in invalid.json()["error"]["message"]
    unsupported = await client.post("/projects", json={**base, "recipe_id": "unknown"})
    assert unsupported.status_code == 422
    created = await client.post("/projects", json={**base, "recipe_id": "segmentation"})
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    assert (await client.get(f"/projects/{project_id}")).json()["recipe_id"] == "segmentation"
    assert (await client.get("/projects")).json()[0]["recipe_id"] == "segmentation"
    assert (await client.patch(f"/projects/{project_id}", json={"name": "Renamed"})).json()["recipe_id"] == "segmentation"


async def test_manifest_receipt_round_trip_and_resume(client, tmp_path, monkeypatch):
    monkeypatch.setattr(imports, "STAGING", tmp_path / "staging")
    monkeypatch.setattr(imports, "STORAGE", tmp_path / "storage")
    project = await _make_project(client, "Intake receipts")
    root = f"/projects/{project['id']}/imports"
    frame = Image.new("RGB", (30, 20), "black")
    exif = frame.getexif()
    exif[274] = 6
    stream = BytesIO()
    frame.save(stream, "JPEG", exif=exif)
    raw = stream.getvalue()

    archive = BytesIO()
    with ZipFile(archive, "w") as output:
        output.writestr("site/image.jpg", raw)
        output.writestr("site/duplicate.jpg", raw)
        output.writestr("site/readme.txt", b"discarded")
        for index in range(8):
            output.writestr(f"folder/{index}.png", _png_bytes(color=(index, 70, 90)))
    manifest = {
        "version": 1, "source": "Camera A", "license": "CC0-1.0", "capture_group": "Default site",
        "files": {
            "site/image.jpg": {"capture_group": "Morning", "split_hint": "validation"},
            "site/missing.png": {"split_hint": "test"},
        },
    }
    files = [
        ("files", ("data.zip", archive.getvalue(), "application/zip")),
        ("manifest", ("intake.json", json.dumps(manifest), "application/json")),
    ]
    preview = await client.post(f"{root}/preview", files=files)
    assert preview.status_code == 201, preview.text
    report = preview.json()
    assert report["receipt"] == {"version": 1, "kind": "manifest", "source": "Camera A", "license": "CC0-1.0", "capture_group": "Default site"}
    assert report["remaining"] == 9
    assert report["skipped_bytes"] == len(raw) + len(b"discarded")
    first, duplicate, skipped = report["entries"][:3]
    assert first["sha256"] == hashlib.sha256(raw).hexdigest()
    assert first["stored_sha256"] != first["sha256"]
    assert (first["width"], first["height"], first["orientation"]) == (20, 30, 6)
    assert first["capture_group"] == "Morning" and first["split_hint"] == "validation"
    assert duplicate["media_id"] == first["media_id"] and duplicate["status"] == "duplicate"
    assert skipped["reason"] == "Unsupported file type."
    assert "missing from the upload" in report["entries"][-1]["reason"]
    action = f"{root}/{report['id']}/apply"
    batch = await client.post(action)
    assert batch.status_code == 200, batch.text
    assert batch.json()["remaining"] == 1
    reopened = (await client.get(root)).json()[0]
    assert reopened == batch.json()
    done = await client.post(action)
    assert done.status_code == 200, done.text
    assert done.json()["remaining"] == 0
    assert [(row.get("media_id"), row.get("sha256")) for row in done.json()["entries"]] == [
        (row.get("media_id"), row.get("sha256")) for row in report["entries"]
    ]
    assert (await client.post(action)).json() == done.json()
    media = (await client.get(f"/projects/{project['id']}/media")).json()
    placed = next(asset for asset in media if asset["id"] == first["media_id"])
    assert placed["capture_group"] == "Morning"
    assert hashlib.sha256(Path(placed["file_path"]).read_bytes()).hexdigest() == first["stored_sha256"]
    duplicate_preview = await client.post(f"{root}/preview", files=files)
    assert duplicate_preview.json()["remaining"] == 0


async def test_intake_rejects_unsafe_paths_and_retries_failed_publication(client, tmp_path, monkeypatch):
    monkeypatch.setattr(imports, "STAGING", tmp_path / "staging")
    monkeypatch.setattr(imports, "STORAGE", tmp_path / "storage")
    project = await _make_project(client, "Intake retry")
    root = f"/projects/{project['id']}/imports"
    files = [("files", (f"{index}.png", _png_bytes(color=(index, 70, 90)), "image/png")) for index in range(2)]
    invalid = await client.post(f"{root}/preview", files=files + [
        ("manifest", ("bad.json", '{"version":1,"files":{"../0.png":{}}}', "application/json")),
    ])
    assert invalid.status_code == 422
    assert (await client.get(root)).json() == []
    preview = (await client.post(f"{root}/preview", files=files)).json()
    real_place = imports._place_image

    def fail_second(row, source, project_id):
        if row["filename"] == "1.png":
            raise OSError("fixture storage failure")
        return real_place(row, source, project_id)

    with monkeypatch.context() as mock:
        mock.setattr(imports, "_place_image", fail_second)
        interrupted = await client.post(f"{root}/{preview['id']}/apply")
    assert interrupted.status_code == 503
    assert not list((tmp_path / "storage").rglob("*.png"))
    assert (await client.get(root)).json()[0]["remaining"] == 2
    completed = await client.post(f"{root}/{preview['id']}/apply")
    assert completed.status_code == 200
    assert all(row["status"] == "imported" for row in completed.json()["entries"])


async def test_video_import_preserves_lineage_and_resumes(client, tmp_path, monkeypatch):
    monkeypatch.setattr(imports, "STAGING", tmp_path / "staging")
    monkeypatch.setattr(imports, "STORAGE", tmp_path / "storage")
    project = await _make_project(client, "Video intake")
    root = f"/projects/{project['id']}/imports"
    source = tmp_path / "site-clip.avi"
    writer = cv2.VideoWriter(str(source), cv2.VideoWriter_fourcc(*"MJPG"), 2, (48, 32))
    assert writer.isOpened()
    for index in range(5):
        writer.write(np.full((32, 48, 3), index * 50, dtype=np.uint8))
    writer.release()

    receipt = json.dumps({
        "source": "Field camera",
        "license": "CC-BY-4.0",
        "capture_group": "Site A",
        "split_hint": "validation",
    })
    preview = await client.post(
        f"{root}/video/preview",
        files={"file": ("site-clip.avi", source.read_bytes(), "video/x-msvideo")},
        data={"every_seconds": "1", "receipt": receipt},
    )
    assert preview.status_code == 201, preview.text
    report = preview.json()
    assert report["receipt"]["kind"] == "video"
    assert report["receipt"]["frame_count"] == report["remaining"] == 3
    assert report["receipt"]["source_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert [row["source_lineage"]["timestamp_seconds"] for row in report["entries"]] == [0.0, 1.0, 2.0]

    session_id = report["id"]
    first = await client.post(f"{root}/{session_id}/apply")
    assert first.status_code == 200, first.text
    assert first.json()["remaining"] == 0
    reopened = (await client.get(root)).json()[0]
    assert reopened["remaining"] == 0
    again = await client.post(f"{root}/{session_id}/apply")
    assert again.status_code == 200
    assert again.json()["remaining"] == 0

    media = (await client.get(f"/projects/{project['id']}/media")).json()
    assert len(media) == 3
    assert all(row["capture_group"] == "Site A" for row in media)
    for row in media:
        lineage = row["source_lineage"]
        assert lineage["kind"] == "video"
        assert lineage["source_name"] == "site-clip.avi"
        assert lineage["source_sha256"] == report["receipt"]["source_sha256"]

    duplicate = await client.post(
        f"{root}/video/preview",
        files={"file": ("site-clip.avi", source.read_bytes(), "video/x-msvideo")},
        data={"every_seconds": "1", "receipt": receipt},
    )
    assert duplicate.status_code == 201
    assert duplicate.json()["remaining"] == 0
    assert all(row["status"] == "duplicate" for row in duplicate.json()["entries"])
