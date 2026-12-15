"""Read standard two-dimensional, manually annotated CVAT image tasks."""

import hashlib
import ipaddress
import json
import math
import posixpath
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from apps.backend.src.modules.datasets.application.export_service import is_polygon_self_intersecting

MAX_RESPONSE_BYTES = 16 * 1024 * 1024


class CvatError(ValueError):
    pass


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def cvat_base_url(value: str) -> str:
    try:
        parsed = urlsplit(value.strip())
        host, port = parsed.hostname, parsed.port
    except ValueError as exc:
        raise CvatError("Enter a valid CVAT server URL.") from exc
    if not host or parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
        raise CvatError("Enter a CVAT server URL without credentials, query parameters, or a fragment.")
    try:
        local = ipaddress.ip_address(host).is_loopback
    except ValueError:
        local = host == "localhost"
    if parsed.scheme != "https" and (parsed.scheme != "http" or not local):
        raise CvatError("Use HTTPS for CVAT servers outside this computer.")
    if port == 0 or any(character in parsed.path for character in ("%", "\\", "\r", "\n")) or ".." in parsed.path.split("/"):
        raise CvatError("Enter a CVAT server URL with a valid deployment path.")
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path.rstrip("/"), "", ""))


class CvatClient:
    def __init__(self, server: str, token: str):
        self.base = cvat_base_url(server)
        token = token.strip()
        if not re.fullmatch(r"[A-Za-z0-9._~-]{1,1000}", token):
            raise CvatError("Enter a valid CVAT personal access token.")
        self.authorization = f"Bearer {token}"
        self.opener = build_opener(ProxyHandler({}), _NoRedirect())

    def get(self, route: str) -> dict:
        request = Request(self.base + "/api/" + route, headers={
            "Authorization": self.authorization, "Accept": "application/vnd.cvat+json, application/json;q=0.9",
        })
        try:
            with self.opener.open(request, timeout=8) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
        except HTTPError as error:
            if error.code in (401, 403):
                raise CvatError("CVAT denied access. Check the token and task permissions.") from None
            if 300 <= error.code < 400:
                raise CvatError("CVAT redirected the request. Enter its final deployment URL.") from None
            raise CvatError(f"CVAT returned HTTP {error.code}.") from None
        except (URLError, TimeoutError, OSError, ValueError):
            raise CvatError("Could not connect to the CVAT server.") from None
        if len(raw) > MAX_RESPONSE_BYTES:
            raise CvatError("The CVAT response is too large. Open a smaller task.")
        try:
            data = json.loads(raw)
        except (ValueError, UnicodeError):
            raise CvatError("CVAT returned an invalid JSON response.") from None
        if not isinstance(data, dict):
            raise CvatError("CVAT returned an unexpected response.")
        return data

    def paginated(self, route: str) -> list[dict]:
        results = []
        for page in range(1, 51):
            data = self.get(f"{route}&page={page}&page_size=100&sort=id")
            chunk = data.get("results")
            if not isinstance(chunk, list) or any(not isinstance(item, dict) for item in chunk):
                raise CvatError("CVAT returned an invalid paginated response.")
            results.extend(chunk)
            if not data.get("next"):
                return results
        raise CvatError("The CVAT task exceeds the supported number of labels or jobs.")


def annotation_digest(annotations: dict) -> str:
    return hashlib.sha256(json.dumps(annotations, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _shape_geometry(shape: dict, width: int, height: int) -> dict | None:
    raw = shape.get("points")
    if shape.get("outside") or shape.get("rotation", 0) != 0 or not isinstance(raw, list):
        return None
    if len(raw) > 4000 or len(raw) % 2 or any(type(value) not in (int, float) or not math.isfinite(value) for value in raw):
        return None
    points = list(zip(raw[::2], raw[1::2], strict=True))
    if not all(0 <= x <= width and 0 <= y <= height for x, y in points):
        return None
    xs, ys = raw[::2], raw[1::2]
    if not xs:
        return None
    bbox = {"x": min(xs), "y": min(ys), "w": max(xs) - min(xs), "h": max(ys) - min(ys)}
    if shape.get("type") == "rectangle" and len(points) == 2:
        annotation_type, coordinates, area = "box", bbox, bbox["w"] * bbox["h"]
    elif shape.get("type") == "polygon" and len(points) >= 3:
        if len(set(points)) != len(points) or is_polygon_self_intersecting(points):
            return None
        area = abs(sum(
            x * points[(index + 1) % len(points)][1] - points[(index + 1) % len(points)][0] * y
            for index, (x, y) in enumerate(points)
        )) / 2
        annotation_type, coordinates = "polygon", {"points": points}
    else:
        return None
    if area <= 0:
        return None
    return {"annotation_type": annotation_type, "coordinates": coordinates, "bbox": bbox, "area": area}


def task_preview(client: CvatClient, task_id: int):
    about = client.get("server/about")
    account = client.get("users/self")
    task = client.get(f"tasks/{task_id}")
    if task.get("mode") != "annotation" or task.get("dimension") != "2d":
        raise CvatError("Select a standard 2D image annotation task.")
    metadata = client.get(f"tasks/{task_id}/data/meta")
    annotations = client.get(f"tasks/{task_id}/annotations/")
    labels = client.paginated(f"labels?task_id={task_id}")
    jobs = client.paginated(f"jobs?task_id={task_id}")
    frames = {}
    image_rows = metadata.get("frames")
    if not isinstance(image_rows, list) or not image_rows:
        raise CvatError("CVAT did not return the task's image frames.")
    included = metadata.get("included_frames")
    numbering = included if included is not None else range(len(image_rows))
    if len(numbering) != len(image_rows):
        raise CvatError("The CVAT task uses a frame layout that cannot be matched safely.")
    deleted = set(metadata.get("deleted_frames") or [])
    for index, image in zip(numbering, image_rows, strict=True):
        if index in deleted:
            continue
        width, height = image.get("width"), image.get("height")
        name = image.get("name")
        if type(index) is not int or type(width) is not int or type(height) is not int or not isinstance(name, str):
            raise CvatError("CVAT returned invalid frame metadata.")
        frames[index] = {
            "frame": index, "name": posixpath.basename(name.replace("\\", "/")),
            "width": width, "height": height, "shapes": [], "unsupported": 0,
        }

    for shape in annotations.get("shapes", []):
        frame = frames.get(shape.get("frame"))
        if frame is not None:
            geometry = _shape_geometry(shape, frame["width"], frame["height"])
            if geometry and type(shape.get("label_id")) is int:
                frame["shapes"].append({**geometry, "label_id": shape["label_id"]})
            else:
                frame["unsupported"] += 1
    unsupported_task_items = len(annotations.get("tags", [])) + len(annotations.get("tracks", []))
    return {
        "server": client.base, "server_version": about.get("version"), "account": account.get("username"),
        "task_id": task_id, "name": task.get("name"), "revision": annotation_digest(annotations),
        "frames": list(frames.values()),
        "labels": [{"id": row["id"], "name": row["name"]} for row in labels],
        "jobs": [{"id": row["id"], "state": row.get("state")} for row in jobs],
        "unsupported_task_items": unsupported_task_items,
    }
