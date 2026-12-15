import asyncio
from pathlib import Path
from zipfile import ZipFile

import pytest
from httpx import ASGITransport, AsyncClient
from PIL import Image
from apps.backend.src.database.session import get_db
from apps.backend.src.main import app
from apps.backend.src.shared.models import MediaAsset
from apps.backend.src.modules.datasets.application.export_service import export_yolo_zip
from sqlalchemy.ext.asyncio import async_sessionmaker


@pytest.fixture
async def annotation_catalog(db_engine, tmp_path):
    sessions = async_sessionmaker(db_engine, expire_on_commit=False)
    async def database_for_request():
        async with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = database_for_request
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            projects = []
            for name in ("Revision tests", "Other project"):
                response = await client.post("/projects", json={
                    "name": name, "task_type": "detection", "classes": [{"name": "Object"}],
                })
                assert response.status_code == 201, response.text
                projects.append(response.json())
            project, other = projects
            async with sessions() as db:
                images = []
                for i in range(2):
                    path = tmp_path / f"{i}.png"
                    Image.new("RGB", (100, 100)).save(path)
                    images.append(MediaAsset(
                        project_id=project["id"], filename=path.name, file_path=str(path), width=100, height=100,
                    ))
                db.add_all(images)
                await db.commit()
            paths = [f"/media/{image.id}/annotations" for image in images]
            yield client, paths, project["classes"][0]["id"], other["classes"][0]["id"]
    finally:
        app.dependency_overrides.pop(get_db, None)


def box(class_id, x=10, **fields):
    bbox = {"x": x, "y": 20, "w": 25, "h": 40}
    return {"project_class_id": class_id, "coordinates": bbox, "bbox": bbox, "area": 1000, **fields}


@pytest.mark.asyncio
async def test_save_updates_id_and_preserves_model_provenance(annotation_catalog):
    client, (path, _), label, _ = annotation_catalog
    first = await client.get(path)
    created = await client.post(path, json=[box(label, is_model_generated=True)], headers={"If-Match": first.headers["etag"]})
    assert created.status_code == 200, created.text
    [original] = created.json()
    edited = await client.post(
        path, json=[box(label, x=16, id=original["id"], is_model_generated=True), box(label, x=18)],
        headers={"If-Match": created.headers["etag"]},
    )
    assert edited.status_code == 200, edited.text
    saved, added = edited.json()
    assert saved["id"] == original["id"]
    assert saved["created_at"] == original["created_at"]
    assert saved["bbox"]["x"] == 16
    assert saved["is_model_generated"] is True
    assert added["id"] != original["id"]
    after = await client.get(path)
    assert edited.headers["etag"] == after.headers["etag"]
    assert created.headers["etag"] != after.headers["etag"]
    assert after.json() == edited.json()


@pytest.mark.asyncio
async def test_two_editors_using_same_revision_cannot_both_save(annotation_catalog):
    client, (path, _), label, _ = annotation_catalog
    initial = await client.get(path)
    revision = initial.headers["etag"]
    first, second = await asyncio.gather(*(
        client.post(path, json=[box(label, x=x)], headers={"If-Match": revision}) for x in [10, 20]
    ))
    assert sorted([first.status_code, second.status_code]) == [200, 412]
    winner = first if first.status_code == 200 else second
    saved = await client.get(path)
    assert saved.json() == winner.json()
    assert saved.headers["etag"] == winner.headers["etag"]


@pytest.mark.asyncio
async def test_invalid_replacements_leave_current_rows_intact(annotation_catalog):
    client, (path, other), label, foreign_label = annotation_catalog
    original = await client.post(path, json=[box(label)])
    foreign = await client.post(other, json=[box(label)])
    [row] = original.json()
    [foreign_row] = foreign.json()
    headers = {"If-Match": original.headers["etag"]}
    invalid_payloads = [
        [box(label, id=row["id"]), box(label, id=row["id"])],
        [box(label, id=foreign_row["id"])],
        [box(foreign_label, id=row["id"])],
        [{**box(label), "annotation_type": "polygon", "coordinates": {"points": [[0, 0], [1]]}}],
        [{**box(label), "annotation_type": "polygon", "coordinates": {"points": [
            {"x": 0, "y": 0}, {"x": 10, "y": 10}, {"x": 10, "y": 0}, {"x": 0, "y": 10},
        ]}}],
    ]
    for payload in invalid_payloads:
        rejection = await client.post(path, json=payload, headers=headers)
        assert rejection.status_code == 400, rejection.text
        assert (await client.get(path)).json() == [row]
    removed = await client.post(path, json=[], headers=headers)
    assert removed.status_code == 200, removed.text
    assert removed.json() == []
    assert (await client.get(other)).json() == [foreign_row]


@pytest.mark.asyncio
async def test_review_history_is_revision_bound_and_gates_dataset_versions(annotation_catalog):
    client, (manual_path, suggestion_path), label, _ = annotation_catalog
    project = next(row for row in (await client.get("/projects")).json() if row["name"] == "Revision tests")
    project_path = f"/projects/{project['id']}"
    media_id = suggestion_path.split("/")[2]
    review_path = f"{project_path}/media/{media_id}/review"
    manual = await client.post(manual_path, json=[box(label)])
    suggestion = await client.post(suggestion_path, json=[box(label, is_model_generated=True)])
    headers = {"If-Match": suggestion.headers["etag"]}
    [model_row] = suggestion.json()
    assert manual.is_success and suggestion.is_success

    async def snapshot():
        response = await client.post(f"{project_path}/dataset-versions", json={"train_ratio": 0.8})
        assert response.is_success, response.text
        return response.json()["image_count"], response.json()["annotation_count"]

    assert await snapshot() == (1, 1)
    missing_note = await client.post(review_path, json={"status": "changes_requested"}, headers=headers)
    assert missing_note.status_code == 400
    requested = await client.post(
        review_path, json={"status": "changes_requested", "notes": "Review the upper edge", "reviewer_name": "QA"},
        headers=headers,
    )
    assert requested.json()["status"] == "changes_requested"
    assert await snapshot() == (1, 1)
    approved = await client.post(
        review_path, json={"status": "approved", "notes": "Reviewed geometry", "reviewer_name": "QA"}, headers=headers,
    )
    assert approved.json()["status"] == "approved"
    assert await snapshot() == (2, 2)

    edited = await client.post(
        suggestion_path, json=[box(label, x=20, id=model_row["id"], is_model_generated=True)], headers=headers,
    )
    assert edited.status_code == 200, edited.text
    stale_approval = await client.post(review_path, json={"status": "approved"}, headers=headers)
    assert stale_approval.status_code == 412
    current = (await client.get(review_path)).json()
    assert current["status"] == "pending"
    assert current["needs_review"] is True
    queue = (await client.get(f"{project_path}/review-queue")).json()
    assert next(item for item in queue if item["media_id"] == media_id)["review_status"] == "pending"
    assert await snapshot() == (1, 1)

    decisions = (await client.get(f"{review_path}/history")).json()
    assert [(entry["status"], entry["notes"]) for entry in decisions] == [
        ("approved", "Reviewed geometry"), ("changes_requested", "Review the upper edge"),
    ]
    assert all(entry["reviewer_name"] == "QA" and entry["annotation_revision"] == headers["If-Match"] for entry in decisions)


@pytest.mark.asyncio
async def test_training_archive_waits_for_approval_of_model_generated_annotations(annotation_catalog, db_engine):
    client, (manual_path, suggestion_path), label, _ = annotation_catalog
    project = next(row for row in (await client.get("/projects")).json() if row["name"] == "Revision tests")
    project_id = project["id"]
    media_id = suggestion_path.split("/")[2]
    await client.post(manual_path, json=[box(label)])
    suggestion = await client.post(suggestion_path, json=[box(label, is_model_generated=True)])
    sessions = async_sessionmaker(db_engine, expire_on_commit=False)

    async with sessions() as db:
        with pytest.raises(ValueError, match="Approve images with model suggestions"):
            await export_yolo_zip(project_id, 0.5, db, strict=True)

    response = await client.post(
        f"/projects/{project_id}/media/{media_id}/review",
        json={"status": "approved", "reviewer_name": "QA"},
        headers={"If-Match": suggestion.headers["etag"]},
    )
    assert response.is_success, response.text
    async with sessions() as db:
        archive_path = await export_yolo_zip(project_id, 0.5, db, strict=True)
    archive = Path(archive_path)
    try:
        with ZipFile(archive) as contents:
            labels = [path for path in contents.namelist() if path.endswith(".txt")]
            assert len(labels) == 2
            assert all(contents.read(label_path).strip() for label_path in labels)
    finally:
        import shutil

        shutil.rmtree(archive.parent)
