"""A bounded STAC client and random-access HTTP reads for cloud-optimized rasters."""

import io
import ipaddress
import json
import re
from collections import OrderedDict
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from urllib.error import HTTPError, URLError

CATALOG_LIMIT = 4 * 1024**2
BLOCK_SIZE = 256 * 1024
RANGE_BUDGET = 24 * 1024**2
MAX_CACHED_BLOCKS = 24


class CatalogError(RuntimeError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _parts(url: str):
    try:
        parsed = urlsplit(url)
        if not parsed.hostname or parsed.username is not None or parsed.password is not None or parsed.fragment or parsed.port == 0:
            raise ValueError
        if parsed.scheme not in ("http", "https") or any(char in url for char in ("\r", "\n", "\\")):
            raise ValueError
        return parsed
    except (TypeError, ValueError):
        raise CatalogError("Use a valid HTTP or HTTPS catalog or asset URL.") from None


def _loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


class HttpRangeReader(io.RawIOBase):
    """Read bounded byte ranges with a small cache and a consistent Content-Range."""

    def __init__(self, url, opener):
        super().__init__()
        self.url = url
        self.opener = opener
        self.length = None
        self.offset = 0
        self.transferred = 0
        self.blocks = OrderedDict()
        self.etag = None

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.offset

    def seek(self, offset, whence=io.SEEK_SET):
        if whence == io.SEEK_CUR:
            offset += self.offset
        elif whence == io.SEEK_END:
            if self.length is None:
                self._block(0)
            offset += self.length
        elif whence != io.SEEK_SET:
            raise ValueError("Unsupported seek mode")
        if offset < 0:
            raise ValueError("Invalid negative seek")
        self.offset = offset
        return self.offset

    def _block(self, start):
        if start in self.blocks:
            self.blocks.move_to_end(start)
            return self.blocks[start]
        if self.transferred + BLOCK_SIZE > RANGE_BUDGET:
            raise CatalogError("This raster window exceeded the download budget. Choose a smaller area.")
        end = start + BLOCK_SIZE - 1
        headers = {"Range": f"bytes={start}-{end}", "Accept-Encoding": "identity"}
        if self.etag:
            headers["If-Match"] = self.etag
        try:
            with self.opener.open(Request(self.url, headers=headers), timeout=12) as result:
                match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", result.headers.get("Content-Range", ""))
                if result.status != 206 or match is None:
                    raise CatalogError("The catalog asset did not support HTTP range reads.")
                received_start, received_end, length = map(int, match.groups())
                if received_start != start or received_end != min(end, length - 1) or received_end < start:
                    raise CatalogError("The raster server returned an unexpected byte range.")
                if self.length is not None and length != self.length:
                    raise CatalogError("The raster changed during its read. Retry the import.")
                etag = result.headers.get("ETag")
                if self.etag and etag != self.etag:
                    raise CatalogError("The raster changed during its read. Retry the import.")
                payload = result.read(received_end - start + 2)
                if len(payload) != received_end - start + 1:
                    raise CatalogError("The raster server returned an incomplete byte range.")
                self.etag = self.etag or etag
                self.length = length
        except (HTTPError, URLError, TimeoutError, OSError) as error:
            raise CatalogError("Could not read the selected cloud raster.") from error
        self.transferred += len(payload)
        self.blocks[start] = payload
        if len(self.blocks) > MAX_CACHED_BLOCKS:
            self.blocks.popitem(last=False)
        return payload

    def read(self, size=-1):
        if self.closed:
            raise ValueError("The range reader is closed")
        if size == 0:
            return b""
        if self.length is None:
            self._block(0)
        remaining = max(0, self.length - self.offset)
        count = remaining if size < 0 else min(size, remaining)
        if count > RANGE_BUDGET:
            raise CatalogError("Select a smaller raster window.")
        chunks = []
        while count:
            start = self.offset // BLOCK_SIZE * BLOCK_SIZE
            inside = self.offset - start
            payload = self._block(start)
            take = min(count, len(payload) - inside)
            chunks.append(payload[inside:inside + take])
            self.offset += take
            count -= take
        return b"".join(chunks)


class StacCatalog:
    def __init__(self, base: str, asset_hosts: str):
        parsed = _parts(base)
        if (parsed.scheme != "https" and not _loopback(parsed.hostname)) or parsed.query:
            raise CatalogError("Use HTTPS for a remote STAC catalog and omit query parameters.")
        self.origin = (parsed.scheme, parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
        self.base = base.strip().rstrip("/")
        self.asset_hosts = {host.strip().casefold() for host in asset_hosts.split(",") if host.strip()}
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def _request(self, route, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        try:
            request = Request(f"{self.base}/{route}", data=data, headers={
                "Accept": "application/geo+json, application/json", "Content-Type": "application/json",
            })
            with self.opener.open(request, timeout=12) as response:
                raw = response.read(CATALOG_LIMIT + 1)
        except HTTPError as error:
            raise CatalogError(f"The STAC catalog returned HTTP {error.code}.") from None
        except (URLError, TimeoutError, OSError, ValueError):
            raise CatalogError("Could not reach the STAC catalog.") from None
        if len(raw) > CATALOG_LIMIT:
            raise CatalogError("The catalog response exceeded the supported size.")
        try:
            result = json.loads(raw)
        except (ValueError, UnicodeError):
            raise CatalogError("The STAC catalog returned invalid JSON.") from None
        if not isinstance(result, dict):
            raise CatalogError("The STAC catalog returned an unexpected response.")
        return result

    def _collection(self, name):
        return self._request(f"collections/{quote(name, safe='')}")

    def search(self, collection, extent, period, cloud_limit):
        response = self._request("search", {
            "collections": [collection], "bbox": extent, "datetime": period, "limit": 20,
        })
        features = response.get("features")
        if not isinstance(features, list):
            raise CatalogError("The catalog did not return a STAC ItemCollection.")
        license_name = self._collection(collection).get("license")
        items = [self.describe(item, collection, license_name) for item in features[:20] if isinstance(item, dict)]
        items = [item for item in items if item["id"] and (item["cloud"] is None or item["cloud"] <= cloud_limit)]
        links = response.get("links")
        return {"items": items, "more": isinstance(links, list) and any(
            isinstance(link, dict) and link.get("rel") == "next" for link in links
        )}

    def get_item(self, collection, item_id):
        item = self._request(f"collections/{quote(collection, safe='')}/items/{quote(item_id, safe='')}")
        if item.get("id") != item_id or item.get("collection") != collection:
            raise CatalogError("The STAC catalog returned a different item than requested.")
        return item, self.describe(item, collection, self._collection(collection).get("license"))

    def _asset_access(self, url):
        if not isinstance(url, str):
            return False
        try:
            parsed = _parts(url)
        except CatalogError:
            return False
        origin = (parsed.scheme, parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
        return origin == self.origin or (parsed.scheme == "https" and origin[2] == 443 and parsed.hostname in self.asset_hosts)

    def describe(self, item, collection, license_name):
        props = item.get("properties") if isinstance(item.get("properties"), dict) else {}
        assets = item.get("assets") if isinstance(item.get("assets"), dict) else {}
        cloud = props.get("eo:cloud_cover")
        return {
            "id": item.get("id") if isinstance(item.get("id"), str) else None,
            "collection": collection,
            "title": props.get("title") if isinstance(props.get("title"), str) else None,
            "datetime": props.get("datetime") if isinstance(props.get("datetime"), str) else None,
            "platform": props.get("platform") if isinstance(props.get("platform"), str) else None,
            "cloud": cloud if type(cloud) in (int, float) and 0 <= cloud <= 100 else None,
            "license": props.get("license") if isinstance(props.get("license"), str) else license_name if isinstance(license_name, str) else None,
            "footprint": item.get("geometry") if isinstance(item.get("geometry"), dict) else None,
            "assets": [{
                "key": key,
                "title": asset.get("title") if isinstance(asset.get("title"), str) else key,
            } for key, asset in assets.items()
                if isinstance(asset, dict) and "cloud-optimized" in str(asset.get("type", "")).lower()
                and self._asset_access(asset.get("href"))][:32],
        }

    def create_reader(self, url):
        if not self._asset_access(url):
            raise CatalogError("The selected raster host is outside the configured catalog asset hosts.")
        return HttpRangeReader(url, self.opener)
