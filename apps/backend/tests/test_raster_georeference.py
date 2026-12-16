import base64
from io import BytesIO

import numpy as np
import pytest
import rasterio
from PIL import Image, ImageDraw
from rasterio.transform import Affine
from rasterio.warp import transform

from apps.backend.src.modules.geoai.interface import geoai_router as geoai
from apps.backend.src.modules.geoai.infrastructure.raster_georeference import world_file_transform
from apps.backend.tests.test_studio_features import _make_project


def _geotiff(path):
    affine = Affine(20, 3, 300000, 2, -21, 3710000)
    pixels = np.full((40, 60), 80, dtype=np.uint8)
    pixels[15:26, 22:37] = 220
    pixels[:, :6] = 0
    with rasterio.open(
        path, "w", driver="GTiff", dtype="uint8", width=60, height=40, count=1,
        crs="EPSG:32629", transform=affine, nodata=0,
    ) as dataset:
        dataset.write(pixels, 1)
    return affine


def test_world_file_center_coordinates_are_shifted_to_the_corner():
    assert world_file_transform(b"2\n0.3\n0.6\n-3\n8\n10") == (2, 0.6, 6.7, 0.3, -3, 11.35)
    for contents in (b"1 2 3", b"1 2 2 4 0 0", b"1 0 0 NaN 0 0"):
        with pytest.raises(ValueError):
            world_file_transform(contents)


async def test_geotiff_preview_control_point_and_import(client, tmp_path, monkeypatch):
    monkeypatch.setattr(geoai, "STORAGE_DIR", str(tmp_path / "images"))
    project = await _make_project(client, "Rotated raster")
    root = f"/projects/{project['id']}/geo"
    path = tmp_path / "rotated.tif"
    affine = _geotiff(path)
    files = {"file": ("rotated.tif", path.read_bytes(), "image/tiff")}
    preview = await client.post(f"{root}/raster", files=files)
    assert preview.status_code == 200, preview.text
    result = preview.json()
    assert result["metadata"]["crs"] == "EPSG:32629"
    assert result["metadata"]["affine"] == list(affine[:6])
    assert result["metadata"]["nodata"] == [0]
    assert result["metadata"]["rotated"]
    assert result["metadata"]["pixel_size"] == pytest.approx([20.09975, 21.2132], rel=1e-5)

    image = Image.open(BytesIO(base64.b64decode(result["preview_png"])))
    x, y = affine @ (30.5, 20.5)
    (lon,), (lat,) = transform("EPSG:32629", "EPSG:4326", [x], [y])
    display_transform = Affine(*result["metadata"]["display_affine"])
    col, row = (~display_transform) @ (lon, lat)
    assert image.getpixel((int(col), int(row))) == (220, 220, 220, 255)
    assert image.getpixel((0, 0))[3] == 0
    assert (await client.get(root)).json() == []
    imported = await client.post(f"{root}/raster?preview=false", files=files)
    assert imported.status_code == 200, imported.text
    image_id = imported.json()["media_id"]
    references = (await client.get(root)).json()
    assert references[0] == {"media_id": image_id, **result["bounds"], "source_metadata": result["metadata"]}
    assert (await client.post(f"{root}/raster?preview=false", files=files)).json()["media_id"] == image_id
    assert (await client.get(f"/media/{image_id}/file")).content.startswith(b"\x89PNG")


async def test_world_file_with_explicit_crs_controls_preview(client):
    project = await _make_project(client, "World file raster")
    path = f"/projects/{project['id']}/geo/raster"
    image = Image.new("RGB", (20, 10), "black")
    ImageDraw.Draw(image).rectangle((4, 3, 10, 6), fill="white")
    stream = BytesIO()
    image.save(stream, "PNG")
    files = {"file": ("sample.png", stream.getvalue(), "image/png")}
    response = await client.post(path, files=files)
    assert response.status_code == 422 and "affine transform and CRS" in response.text
    files["world_file"] = ("sample.pgw", b"0.001\n0\n0\n-0.001\n-7.5995\n33.9995", "text/plain")
    request = await client.post(path, files=files)
    assert request.status_code == 422 and "EPSG CRS code" in request.text
    request = await client.post(path, files=files, data={"epsg": "EPSG:4326"})
    assert request.status_code == 200, request.text
    report = request.json()
    assert report["metadata"]["georeference"] == "world_file"
    assert report["bounds"] == pytest.approx({"west": -7.6, "east": -7.58, "south": 33.99, "north": 34})
    rendered = Image.open(BytesIO(base64.b64decode(report["preview_png"])))
    assert rendered.getpixel((6, 5)) == (255, 255, 255, 255)
