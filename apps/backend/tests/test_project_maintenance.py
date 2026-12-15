from io import BytesIO

from PIL import Image
from apps.backend.src.shared.models import ProjectClassRetirement
from apps.backend.src.modules.system.interface import system_router as system


async def _catalog(client):
    response = await client.post("/projects", json={
        "name": "Maintenance", "task_type": "detection",
        "classes": [{"name": "Source"}, {"name": "Destination"}, {"name": "Unused"}],
    })
    assert response.status_code == 201, response.text
    project = response.json()
    image = BytesIO()
    Image.new("RGB", (30, 20)).save(image, format="PNG")
    path = f"/projects/{project['id']}"
    upload = await client.post(f"{path}/media", files=[("files", ("frame.png", image.getvalue(), "image/png"))])
    assert upload.is_success, upload.text
    media = upload.json()["media_assets"][0]
    classes = {label["name"]: label["id"] for label in project["classes"]}
    return path, f"/media/{media['id']}/annotations", classes


def _box(class_id, x=1):
    return {"project_class_id": class_id, "coordinates": {"x": x, "y": 2, "w": 4, "h": 5},
            "bbox": {"x": x, "y": 2, "w": 4, "h": 5}, "area": 20}


async def test_project_metadata_and_class_rename_keep_annotation_ids(client):
    path, annotations, classes = await _catalog(client)
    existing, = (await client.post(annotations, json=[_box(classes["Source"])] )).json()
    updated = await client.patch(path, json={"name": "Renamed Project", "classes": [
        {"name": "Source", "color": "#124567"}, {"name": "Destination"}, {"name": "Unused"},
    ]})
    assert updated.status_code == 200, updated.text
    assert {label["name"]: label["id"] for label in updated.json()["classes"]} == classes
    assert (await client.patch(f"{path}/classes/{classes['Source']}", json={"name": "destination"})).status_code == 409
    renamed = await client.patch(f"{path}/classes/{classes['Source']}", json={"name": " New name "})
    assert renamed.json()["id"] == classes["Source"]
    assert renamed.json()["name"] == "New name"
    assert (await client.get(annotations)).json() == [existing]
    forbidden = await client.patch(path, json={"force": True, "classes": [{"name": "Destination"}]})
    assert forbidden.status_code == 409
    assert (await client.get(annotations)).json() == [existing]


async def test_class_merge_rechecks_impact_preserves_annotations_and_records_history(client, db_session):
    path, annotations, classes = await _catalog(client)
    source, destination = classes["Source"], classes["Destination"]
    before = await client.post(annotations, json=[_box(source)])
    annotation_id = before.json()[0]["id"]
    class_path = f"{path}/classes/{source}"
    assert (await client.post(f"{class_path}/retirement-preview", json={})).status_code == 409
    preview = await client.post(f"{class_path}/retirement-preview", json={"destination_id": destination})
    assert preview.is_success, preview.text
    plan = preview.json()
    assert (plan["annotation_count"], plan["image_count"]) == (1, 1)
    await client.post(annotations, json=[{**_box(source, x=3), "id": annotation_id}], headers={"If-Match": before.headers["etag"]})
    rejected = await client.post(f"{class_path}/retire", json={"destination_id": destination, "revision": plan["revision"]})
    assert rejected.status_code == 409
    fresh = (await client.post(f"{class_path}/retirement-preview", json={"destination_id": destination})).json()
    applied = await client.post(f"{class_path}/retire", json={"destination_id": destination, "revision": fresh["revision"]})
    assert applied.is_success, applied.text
    row, = (await client.get(annotations)).json()
    assert (row["id"], row["project_class_id"], row["bbox"]["x"]) == (annotation_id, destination, 3)
    history = await db_session.get(ProjectClassRetirement, source)
    assert history.annotation_count == 1 and history.destination_id == destination
    assert source not in {label["id"] for label in (await client.get(path)).json()["classes"]}

    remaining = f"{path}/classes/{classes['Unused']}"
    preview = (await client.post(f"{remaining}/retirement-preview", json={})).json()
    assert (await client.post(f"{remaining}/retire", json={"revision": preview["revision"]})).is_success
    assert (await client.post(f"{path}/classes/{destination}/retirement-preview", json={})).status_code == 409


async def test_diagnostics_reports_actual_available_runtime_versions(client, monkeypatch):
    def installed(name):
        if name == "albumentations":
            return "2.0.test"
        raise system.PackageNotFoundError(name)

    monkeypatch.setattr(system, "version", installed)
    response = await client.get("/system/diagnostics")
    assert response.is_success
    report = response.json()
    assert report["packages"]["albumentations"] == "2.0.test"
    assert report["packages"]["torch"] is None and report["cuda_devices"] == []
    assert report["free_bytes"] > 0 and report["python_version"]
