import hashlib
from io import BytesIO

from PIL import Image, ImageDraw, PngImagePlugin

from apps.backend.src.shared.models import DatasetVersion
from apps.backend.tests.test_studio_features import _make_project


def _capture(index):
    image = Image.new("RGB", (160, 100), "black")
    draw = ImageDraw.Draw(image)
    if index < 3:
        draw.rectangle((40 + index, 22, 135 + index, 70), fill="yellow")
    else:
        for position in range(0, 160, 20):
            draw.rectangle((position, 0, position + 8, 95), fill="cyan")
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("fixture", str(index))
    stream = BytesIO()
    image.save(stream, "PNG", pnginfo=metadata)
    return stream.getvalue()


async def test_dataset_doctor_finds_and_repairs_split_leakage(client, db_session):
    project = await _make_project(client, "Doctor")
    root = f"/projects/{project['id']}"
    doctor = f"{root}/dataset-doctor"
    payloads = [_capture(i) for i in range(4)]
    files = [("files", (f"capture-{i}.png", data, "image/png")) for i, data in enumerate(payloads)]
    imported = await client.post(f"{root}/media", files=files)
    assert imported.status_code == 200
    first, second, other, independent = imported.json()["media_assets"]
    for asset, group in ((first, "flight 01"), (second, "flight 02"), (other, "flight 02")):
        assert (await client.patch(f"/media/{asset['id']}/capture-group", json={"capture_group": group})).status_code == 200
    frozen = DatasetVersion(
        project_id=project["id"], version=1, sha256="a" * 64, image_count=4, annotation_count=0, train_ratio=0.75,
        manifest={"images": [
            {"media_id": asset["id"], "sha256": hashlib.sha256(payloads[index]).hexdigest(),
             "split": "train" if index % 2 == 0 else "val"} for index, asset in enumerate([first, second, other, independent])
        ]},
    )
    db_session.add(frozen)
    await db_session.commit()
    version_id = frozen.id
    before = (await client.get(doctor)).json()
    assert before["missing_count"] == 4
    assert all(row["count"] == 0 for row in before["class_counts"])
    assert before["version"]["number"] == 1 and before["leakage_count"] > 0
    assert any("group" in row["reasons"] for row in before["pairs"])
    assert any(row["leakage"] and "visual" in row["reasons"] for row in before["pairs"])
    selection = {"a": first["id"], "b": second["id"], "group_a": "flight 01", "group_b": "flight 02"}
    merged = await client.post(f"{doctor}/group", json=selection)
    assert merged.status_code == 200, merged.text
    assert merged.json() == {"capture_group": "flight 01", "image_count": 3}
    assert (await client.post(f"{doctor}/group", json=selection)).status_code == 409
    assert (await client.post(f"{doctor}/group", json={**selection, "b": "missing"})).status_code == 404
    original = (await client.get(f"/dataset-versions/{version_id}/manifest")).json()["manifest"]
    assert original["images"][1]["split"] == "val"
    snapshot = await client.post(f"{root}/dataset-versions", json={"description": "Repaired split"})
    assert snapshot.status_code == 201, snapshot.text
    saved = (await client.get(f"/dataset-versions/{snapshot.json()['id']}/manifest")).json()["manifest"]
    grouped = [row for row in saved["images"] if row["capture_group"] == "flight 01"]
    assert len(grouped) == 3 and len({row["split"] for row in grouped}) == 1
    refreshed = (await client.get(doctor)).json()
    assert refreshed["version"]["number"] == 2
    assert refreshed["leakage_count"] == 0

    reset = await client.post(f"{doctor}/scan/reset")
    assert reset.status_code == 200
    assert reset.json()["scan"]["cursor"] == 0
    first_batch = await client.post(f"{doctor}/scan/step")
    assert first_batch.status_code == 200
    scan = first_batch.json()
    assert scan["scan"]["status"] == "completed"
    assert scan["scan"]["cursor"] == scan["scan"]["image_count"] == 4
    repeated = await client.post(f"{doctor}/scan/step")
    assert repeated.status_code == 200
    assert repeated.json() == scan
