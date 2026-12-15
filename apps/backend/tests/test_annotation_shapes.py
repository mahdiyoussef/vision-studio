import json
from io import BytesIO
from zipfile import ZipFile

import pytest

from test_studio_features import _make_project, _upload


def shapes(class_id):
    rows = [
        ("box", [], {"x": 1, "y": 2, "w": 10, "h": 12}),
        ("polygon", [[30, 10], [55, 10], [37, 35]], {"x": 30, "y": 10, "w": 25, "h": 25}),
        ("point", [[65, 20]], {"x": 65, "y": 20, "w": 0, "h": 0}),
        ("line", [[70, 20], [90, 20]], {"x": 70, "y": 20, "w": 20, "h": 0}),
        ("polyline", [[100, 10], [130, 20], [100, 35]], {"x": 100, "y": 10, "w": 30, "h": 25}),
        ("circle", [[110, 75], [110, 87]], {"x": 98, "y": 63, "w": 24, "h": 24}),
    ]
    return [
        {"project_class_id": class_id, "annotation_type": kind, "bbox": box,
         "coordinates": {"points": points} if points else box}
        for kind, points, box in rows
    ]


@pytest.mark.asyncio
async def test_shapes_persist_and_round_trip_through_labelme(client):
    project = await _make_project(client)
    project_id = project["id"]
    first, second = await _upload(client, project_id, 2)
    path = f"/media/{first['id']}/annotations"
    expected = shapes(project["classes"][0]["id"])
    saved = await client.post(path, json=expected)
    assert saved.status_code == 200, saved.text
    assert {item["id"]: item for item in saved.json()} == {
        item["id"]: item for item in (await client.get(path)).json()
    }
    actual = {item["annotation_type"]: item for item in saved.json()}
    assert actual["circle"]["area"] == pytest.approx(452.38934)
    assert actual["point"]["area"] == actual["line"]["area"] == actual["polyline"]["area"] == 0

    external = await client.get(path + "/labelme")
    assert external.status_code == 200, external.text
    document = external.json()
    assert document["imageWidth"] == 160
    assert document["imageHeight"] == 120
    assert {item["shape_type"] for item in document["shapes"]} == {
        "rectangle", "polygon", "point", "line", "linestrip", "circle",
    }
    imported = await client.post(f"/projects/{project_id}/media/{second['id']}/import-annotations",
                                 files={"file": ("annotations.json", json.dumps(document), "application/json")})
    assert imported.status_code == 200, imported.text
    assert imported.json()["imported_annotations"] == 6
    for result in (await client.get(f"/media/{second['id']}/annotations")).json():
        original = actual[result["annotation_type"]]
        assert result["bbox"] == pytest.approx(original["bbox"])
        if result["annotation_type"] == "box":
            assert result["coordinates"] == pytest.approx(original["coordinates"])
        else:
            for point, expected_point in zip(result["coordinates"]["points"], original["coordinates"]["points"], strict=True):
                assert point == pytest.approx(expected_point)

    coco = await client.post(f"/projects/{project_id}/export", json={"format": "coco", "train_ratio": .5})
    boxes = coco.json()["annotations"]
    assert len(boxes) == 6
    assert any(len(ann["segmentation"]) == 1 and len(ann["segmentation"][0]) == 64 for ann in boxes)
    yolo = await client.post(f"/projects/{project_id}/export", json={"format": "yolo", "train_ratio": .5})
    assert yolo.status_code == 200, yolo.text
    with ZipFile(BytesIO(yolo.content)) as archive:
        labels = [name for name in archive.namelist() if name.endswith(".txt")]
        assert len(labels) == 2
        assert all(len(archive.read(label).splitlines()) == 3 for label in labels)
    lint = await client.post(f"/projects/{project_id}/lint")
    assert lint.status_code == 200, lint.text
    markers = {item["id"] for item in saved.json() if item["annotation_type"] in {"point", "line", "polyline"}}
    assert all(flag["annotation_id"] not in markers for flag in lint.json()["flags"])


@pytest.mark.asyncio
async def test_external_annotation_import_previews_maps_and_checks_stale_revision(client):
    project = await _make_project(client)
    project_id = project["id"]
    media, = await _upload(client, project_id, 1)
    document = {
        "version": "5.0.0",
        "flags": {},
        "shapes": [
            {"label": project["classes"][0]["name"], "shape_type": "rectangle",
             "points": [[10, 10], [40, 30]], "flags": {}, "group_id": None},
            {"label": "new-sign", "shape_type": "polygon",
             "points": [[50, 20], [70, 20], [60, 40]], "flags": {}, "group_id": None},
        ],
        "imageData": None,
        "imagePath": "test.png",
        "imageWidth": 160,
        "imageHeight": 120,
    }
    preview = await client.post(
        f"/projects/{project_id}/media/{media['id']}/import-annotations/preview",
        files={"file": ("labels.json", json.dumps(document), "application/json")},
    )
    assert preview.status_code == 200, preview.text
    report = preview.json()
    assert report["format"] == "labelme"
    assert report["ready"] == 2
    assert report["categories"][0]["class_id"] == project["classes"][0]["id"]
    assert report["categories"][1]["class_id"] is None
    assert report["losses"][0]["reason"].startswith("A new project")

    mapping = {project["classes"][0]["name"]: project["classes"][0]["id"], "new-sign": None}
    applied = await client.post(
        f"/projects/{project_id}/media/{media['id']}/import-annotations",
        files={"file": ("labels.json", json.dumps(document), "application/json")},
        data={"mapping": json.dumps(mapping), "revision": report["revision"]},
    )
    assert applied.status_code == 200, applied.text
    assert applied.json()["imported_annotations"] == 1
    assert applied.json()["new_classes_created"] == []
    stale = await client.post(
        f"/projects/{project_id}/media/{media['id']}/import-annotations",
        files={"file": ("labels.json", json.dumps(document), "application/json")},
        data={"mapping": json.dumps(mapping), "revision": report["revision"]},
    )
    assert stale.status_code == 409


@pytest.mark.asyncio
async def test_invalid_shape_updates_leave_previous_revision_intact(client):
    project = await _make_project(client)
    media, = await _upload(client, project["id"], 1)
    path = f"/media/{media['id']}/annotations"
    existing = shapes(project["classes"][0]["id"])
    saved = await client.post(path, json=existing)
    assert saved.status_code == 200
    for invalid in [
        {**existing[2], "coordinates": {"points": [[10, 10], [15, 15]]}},
        {**existing[3], "coordinates": {"points": [[10, 10], [10, 10]]}},
        {**existing[5], "coordinates": {"points": [[5, 5], [5, 20]]}, "bbox": {"x": -10, "y": -10, "w": 30, "h": 30}},
    ]:
        rejected = await client.post(path, json=[invalid], headers={"If-Match": saved.headers["ETag"]})
        assert rejected.status_code == 400, rejected.text
    current = await client.get(path)
    assert current.headers["ETag"] == saved.headers["ETag"]
    assert {item["id"]: item for item in current.json()} == {item["id"]: item for item in saved.json()}
