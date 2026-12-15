import pytest
from sqlalchemy import func, select

from apps.backend.src.shared.models import MediaAsset, MediaGeoReference
from apps.backend.tests.test_studio_features import _make_project, _upload


BOUNDS = {"west": -7.7, "south": 33.5, "east": -7.5, "north": 33.7}


@pytest.mark.asyncio
async def test_placement_lifecycle_and_project_isolation(client, db_session):
    project = await _make_project(client, "Geo project")
    other = await _make_project(client, "Other project")
    image, second = await _upload(client, project["id"], 2)
    root = f"/projects/{project['id']}/geo"
    other_root = f"/projects/{other['id']}/geo"
    uri = f"{root}/media/{image['id']}"

    assert (await client.get(root)).json() == []
    assert (await client.get("/projects/missing/geo")).status_code == 404
    assert (await client.put(f"{other_root}/media/{image['id']}", json=BOUNDS)).status_code == 404
    assert (await client.delete(f"{other_root}/media/{image['id']}")).status_code == 404
    assert (await client.put(f"{root}/media/missing", json=BOUNDS)).status_code == 404

    saved = await client.put(uri, json=BOUNDS)
    assert saved.status_code == 200, saved.text
    assert saved.json() == {"media_id": image["id"], **BOUNDS}
    assert (await client.get(root)).json() == [saved.json()]
    assert (await client.get(other_root)).json() == []

    changed = await client.put(uri, json={**BOUNDS, "west": -8})
    assert changed.status_code == 200, changed.text
    assert (await client.get(root)).json() == [{"media_id": image["id"], **BOUNDS, "west": -8.0}]
    assert (await client.delete(uri)).status_code == 204
    assert (await client.delete(uri)).status_code == 204
    assert (await client.get(root)).json() == []

    assert (await client.put(f"{root}/media/{second['id']}", json=BOUNDS)).status_code == 200
    assert (await client.delete(f"/projects/{project['id']}")).status_code == 204
    assert await db_session.scalar(select(func.count()).select_from(MediaGeoReference)) == 0


@pytest.mark.asyncio
async def test_invalid_placement_does_not_replace_saved_bounds(client, db_session):
    project = await _make_project(client, "Geo validation")
    image, undimensioned = await _upload(client, project["id"], 2)
    root = f"/projects/{project['id']}/geo"
    uri = f"{root}/media/{image['id']}"
    saved = await client.put(uri, json=BOUNDS)
    assert saved.status_code == 200

    for bad_bounds in (
        {**BOUNDS, "west": "-7.7"},
        {**BOUNDS, "north": True},
        {**BOUNDS, "unknown": 0},
        {**BOUNDS, "south": 34},
        {**BOUNDS, "east": -7.7},
        {**BOUNDS, "west": 170, "east": -170},
        {**BOUNDS, "north": 91},
        {**BOUNDS, "west": -181},
        {"west": 1, "east": 2, "north": 10},
    ):
        invalid = await client.put(uri, json=bad_bounds)
        assert invalid.status_code == 422, invalid.text
        assert invalid.json()["error"]["request_id"] == invalid.headers["X-Request-ID"]

    nonfinite = await client.put(
        uri, content='{"west": -1e1000, "south": 1, "east": 2, "north": 3}',
        headers={"Content-Type": "application/json"},
    )
    assert nonfinite.status_code == 422, nonfinite.text
    reversed_bounds = await client.put(uri, json={**BOUNDS, "west": 170, "east": -170})
    assert reversed_bounds.json()["error"]["message"].startswith("West must be less than east.")
    legacy_image = await db_session.get(MediaAsset, undimensioned["id"])
    legacy_image.width = None
    await db_session.commit()
    invalid = await client.put(f"{root}/media/{undimensioned['id']}", json=BOUNDS)
    assert invalid.status_code == 422, invalid.text
    assert (await client.get(root)).json() == [saved.json()]
