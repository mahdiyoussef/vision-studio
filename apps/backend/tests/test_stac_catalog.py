import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import numpy as np
import pytest
import rasterio
from rasterio.shutil import copy
from rasterio.transform import Affine

from apps.backend.src.config.settings import settings
from apps.backend.src.modules.geoai.interface import geoai_router as geoai
from apps.backend.tests.test_studio_features import _make_project

COLLECTION = "sentinel-test"
ITEM = "item-with-missing-cloud"
BOUNDS = {"west": -7.6, "south": 33.99, "east": -7.59, "north": 34}


@pytest.fixture
def stac_fixture(tmp_path, monkeypatch):
    path = tmp_path / "source.tif"
    tiled = tmp_path / "cloud.tif"
    with rasterio.open(
        path, "w", driver="GTiff", dtype="uint8", width=2000, height=2000, count=1,
        crs="EPSG:4326", transform=Affine(0.0001, 0, -7.6, 0, -0.0001, 34),
    ) as source:
        values = np.random.default_rng(17).integers(20, 255, (2000, 2000), dtype=np.uint8)
        source.write(values, 1)
    copy(path, tiled, driver="COG", compress="NONE", blocksize=256)
    blob = tiled.read_bytes()
    events = {"search": [], "ranges": []}

    class Fixture(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def respond(self, data):
            raw = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def item(self, identifier, cloud=None):
            props = {"platform": "sentinel-2", "datetime": "2025-03-02T01:02:03Z"}
            if cloud is not None:
                props["eo:cloud_cover"] = cloud
            return {
                "id": identifier, "collection": COLLECTION, "properties": props,
                "geometry": {"type": "Polygon", "coordinates": [[[-7.6, 34], [-7.4, 34], [-7.4, 33.8], [-7.6, 34]]]},
                "assets": {
                    "visual": {"href": f"{base}/asset.tif", "type": "image/tiff; profile=cloud-optimized", "title": "Visual"},
                    "excluded": {"href": f"{base}/small.png", "type": "image/png"},
                    "foreign": {"href": "http://10.0.0.1/asset.tif", "type": "image/tiff; profile=cloud-optimized"},
                },
            }

        def do_POST(self):
            if self.path != "/stac/search":
                self.send_error(404)
                return
            events["search"].append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.respond({"features": [self.item(ITEM), self.item("cloudy", 80)],
                          "links": [{"rel": "next", "href": "untrusted-next-url"}]})

        def do_GET(self):
            if self.path == f"/stac/collections/{COLLECTION}":
                self.respond({"license": "CC-BY-4.0"})
            elif self.path == f"/stac/collections/{COLLECTION}/items/{ITEM}":
                self.respond(self.item(ITEM))
            elif self.path == "/asset.tif":
                requested = self.headers.get("Range")
                events["ranges"].append(requested)
                match = re.fullmatch(r"bytes=(\d+)-(\d+)", requested or "")
                if not match:
                    self.send_error(416)
                    return
                start, end = map(int, match.groups())
                end = min(end, len(blob) - 1)
                self.send_response(206)
                self.send_header("ETag", '"stac-fixture"')
                self.send_header("Content-Range", f"bytes {start}-{end}/{len(blob)}")
                self.send_header("Content-Length", str(end - start + 1))
                self.end_headers()
                self.wfile.write(blob[start:end + 1])
            else:
                self.send_error(404)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
    base = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setattr(settings, "STAC_CATALOG_URL", base + "/stac")
    monkeypatch.setattr(settings, "STAC_ASSET_HOSTS", "")
    monkeypatch.setattr(geoai, "STORAGE_DIR", str(tmp_path / "images"))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield events, len(blob)
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


async def test_catalog_search_preview_and_import_read_only_cog_windows(client, stac_fixture):
    events, blob_size = stac_fixture
    project = await _make_project(client, "STAC Search")
    root = f"/projects/{project['id']}/geo"
    search = {"collection": COLLECTION, "bounds": BOUNDS, "start": "2025-03-01", "end": "2025-03-07", "max_cloud": 25}
    invalid = await client.post(f"{root}/stac/search", json={**search, "start": "2025-06-01"})
    assert invalid.status_code == 422 and events["search"] == []
    result = await client.post(f"{root}/stac/search", json=search)
    assert result.status_code == 200, result.text
    assert [row["id"] for row in result.json()["items"]] == [ITEM]
    assert result.json()["items"][0]["cloud"] is None and result.json()["more"]
    assert result.json()["items"][0]["assets"] == [{"key": "visual", "title": "Visual"}]
    assert events["search"] == [{
        "collections": [COLLECTION], "bbox": [-7.6, 33.99, -7.59, 34],
        "datetime": "2025-03-01T00:00:00Z/2025-03-07T23:59:59Z", "limit": 20,
    }]
    selected = {"collection": COLLECTION, "item_id": ITEM, "asset": "visual", "bounds": BOUNDS}
    blocked = await client.post(f"{root}/stac/raster", json={**selected, "asset": "foreign"})
    assert blocked.status_code == 422 and not events["ranges"]
    preview = await client.post(f"{root}/stac/raster", json=selected)
    assert preview.status_code == 200, preview.text
    assert preview.json()["metadata"]["display_dimensions"] == [100, 100]
    assert preview.json()["bounds"] == pytest.approx(BOUNDS)
    assert events["ranges"] and all(header.startswith("bytes=") for header in events["ranges"])
    total = sum(int(end) - int(start) + 1 for start, end in
                [re.fullmatch(r"bytes=(\d+)-(\d+)", header).groups() for header in events["ranges"]])
    assert total < blob_size / 2
    assert (await client.get(root)).json() == []
    imported = await client.post(f"{root}/stac/raster?preview=false", json=selected)
    assert imported.status_code == 200, imported.text
    rows = (await client.get(root)).json()
    assert len(rows) == 1 and rows[0]["media_id"] == imported.json()["media_id"]
    provenance = rows[0]["source_metadata"]["stac"]
    assert provenance["item_id"] == ITEM and provenance["license"] == "CC-BY-4.0"
    assert provenance["footprint"]["type"] == "Polygon"
    assert provenance["retrieved_at"]
