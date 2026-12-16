import json

from test_studio_features import _make_project, _png_bytes


async def upload(client, project_id, *names):
    response = await client.post(f"/projects/{project_id}/media", files=[
        ("files", (name, _png_bytes((100 + index, 90, 40)), "image/png"))
        for index, name in enumerate(names)
    ])
    assert response.status_code == 200, response.text
    return response.json()["media_assets"]


async def send(client, project_id, action, document, mapping=None, revision=None):
    data = {"mapping": json.dumps(mapping or {})}
    if revision is not None:
        data["revision"] = revision
    return await client.post(
        f"/projects/{project_id}/annotation-imports/coco/{action}",
        files={"file": ("annotations.json", json.dumps(document), "application/json")}, data=data,
    )


async def test_coco_mapping_loss_report_and_export_round_trip(client):
    project = await _make_project(client, "COCO import")
    project_id = project["id"]
    image, second = await upload(client, project_id, "street.png", "park.png")
    doc = {
        "images": [
            {"id": 1, "file_name": "sequence/street.png", "width": 160, "height": 120},
            {"id": 2, "file_name": "park.png", "width": 160, "height": 120},
            {"id": 3, "file_name": "missing.png", "width": 160, "height": 120},
        ],
        "categories": [{"id": 1, "name": "car"}, {"id": 2, "name": "person"}],
        "annotations": [
            {"id": 1, "image_id": 1, "category_id": 1, "bbox": [2, 3, 50, 25]},
            {"id": 2, "image_id": 1, "category_id": 1, "bbox": [2, 3, 50, 25]},
            {"id": 3, "image_id": 2, "category_id": 2, "segmentation": [[6, 3, 24, 3, 6, 28, 6, 3]]},
            {"id": 4, "image_id": 2, "category_id": 1, "segmentation": {"counts": "abc", "size": [160, 120]}},
            {"id": 5, "image_id": 3, "category_id": 1, "bbox": [1, 3, 10, 20]},
            {"id": 6, "image_id": 99, "category_id": 1, "bbox": [1, 3, 10, 20]},
        ],
    }
    preview = await send(client, project_id, "preview", doc)
    assert preview.status_code == 200, preview.text
    report = preview.json()
    assert report["ready"] == 1 and report["orphan_annotations"] == [6]
    assert report["images"][0]["duplicates"] == 1
    assert len(report["images"][1]["issues"]) == 2
    assert report["images"][2]["reason"] == "Import this image into the project first."
    assert (await client.get(f"/media/{image['id']}/annotations")).json() == []

    mapping = {"2": project["classes"][1]["id"]}
    revised = (await send(client, project_id, "preview", doc, mapping)).json()
    assert revised["ready"] == 2
    assert (await send(client, project_id, "apply", doc, mapping, report["revision"])).status_code == 409
    assert (await send(client, project_id, "preview", doc, mapping, revised["revision"])).json()["ready"] == 2
    result = await send(client, project_id, "apply", doc, mapping, revised["revision"])
    assert result.status_code == 200 and result.json()["imported"] == 2
    assert (await send(client, project_id, "apply", doc, mapping, revised["revision"])).status_code == 409

    annotations = (await client.get(f"/media/{second['id']}/annotations")).json()
    assert annotations[0]["coordinates"]["points"] == [[6, 3], [24, 3], [6, 28]]
    assert annotations[0]["bbox"] == {"x": 6, "y": 3, "w": 18, "h": 25}
    assert annotations[0]["area"] == 225
    assert annotations[0]["is_model_generated"] is False
    exported = await client.post(f"/projects/{project_id}/export", json={"format": "coco"})
    assert exported.status_code == 200, exported.text
    rerun = (await send(client, project_id, "preview", exported.json())).json()
    assert rerun["ready"] == 0
    assert sum(row["duplicates"] for row in rerun["images"]) == 2
    assert not any(row["issues"] for row in rerun["images"])


async def test_coco_rejects_stale_labels_and_reports_bad_geometry(client):
    project = await _make_project(client, "COCO revisions")
    project_id = project["id"]
    media, = await upload(client, project_id, "test.png")
    class_id = project["classes"][0]["id"]
    document = {
        "images": [{"id": 0, "file_name": "test.png", "width": 160, "height": 120}],
        "categories": [{"id": 0, "name": "car"}],
        "annotations": [
            {"id": 1, "image_id": 0, "category_id": 0, "bbox": [20, 10, 20, 20]},
            {"id": 2, "image_id": 0, "category_id": 0, "bbox": [159, 10, 3, 2]},
            {"id": 3, "image_id": 0, "category_id": 0, "segmentation": [[0, 0, 15, 15, 0, 15, 15, 0]]},
        ],
    }
    preview = (await send(client, project_id, "preview", document)).json()
    assert ["extends outside" in issue["reason"] for issue in preview["images"][0]["issues"]] == [True, False]
    assert "intersecting" in preview["images"][0]["issues"][1]["reason"]
    geo = {"x": 1, "y": 2, "w": 3, "h": 4}
    existing = await client.post(f"/media/{media['id']}/annotations", json=[
        {"project_class_id": class_id, "coordinates": geo, "bbox": geo},
    ])
    assert existing.status_code == 200
    assert (await send(client, project_id, "apply", document, revision=preview["revision"])).status_code == 409
    assert (await send(client, project_id, "apply", document)).status_code == 422
    assert (await send(client, project_id, "preview", document, {"0": "outside-project"})).status_code == 422
    current = (await send(client, project_id, "preview", document)).json()
    assert (await send(client, project_id, "apply", document, revision=current["revision"])).status_code == 200
    saved = (await client.get(f"/media/{media['id']}/annotations")).json()
    assert len(saved) == 2 and existing.json()[0]["id"] in {row["id"] for row in saved}
