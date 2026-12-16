"""Plan a loss-aware COCO import against the current project catalog."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
from math import isfinite
from pathlib import PurePosixPath

from apps.backend.src.modules.labeling.application.annotation_revision import annotation_revision
from apps.backend.src.modules.labeling.domain.polygon_geometry import is_polygon_self_intersecting

MAX_DOCUMENT_BYTES = 16 * 1024**2
MAX_POLYGON_VERTICES = 512


def parse_coco(content):
    try:
        document = json.loads(content)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise ValueError("Choose a valid COCO JSON file.") from exc
    if not isinstance(document, dict):
        raise ValueError("A COCO dataset must be a JSON object.")
    for section in ("images", "categories", "annotations"):
        rows = document.get(section)
        if not isinstance(rows, list) or any(not isinstance(row, dict) or type(row.get("id")) is not int for row in rows):
            raise ValueError(f"The COCO {section} section needs a list of objects with integer IDs.")
        if len({row["id"] for row in rows}) != len(rows):
            raise ValueError(f"The COCO {section} section contains duplicate IDs.")
    for row in document["images"]:
        if not isinstance(row.get("file_name"), str) or not filename(row["file_name"]):
            raise ValueError("Each COCO image needs a filename.")
    for row in document["categories"]:
        if not isinstance(row.get("name"), str) or not row["name"].strip():
            raise ValueError("Each COCO category needs a name.")
    return document


def filename(value):
    return PurePosixPath(value.replace("\\", "/").rstrip("/")).name


def numbers(values, expected):
    if not isinstance(values, list) or len(values) != expected:
        raise ValueError("Geometry has missing or invalid coordinates.")
    if any(type(value) not in (int, float) or abs(value) > 10**9 or not isfinite(value) for value in values):
        raise ValueError("Geometry has missing or invalid coordinates.")
    return list(map(float, values))


def annotation_fields(row, width, height, class_id):
    if row.get("iscrowd"):
        raise ValueError("Crowd annotations are unsupported.")
    segmentation = row.get("segmentation")
    if segmentation not in (None, []):
        if not isinstance(segmentation, list) or len(segmentation) != 1:
            raise ValueError("RLE masks and polygons with multiple parts are unsupported.")
        coordinates = segmentation[0]
        if not isinstance(coordinates, list) or not 6 <= len(coordinates) <= 2 * MAX_POLYGON_VERTICES or len(coordinates) % 2:
            raise ValueError("Polygon needs 3–512 coordinate pairs.")
        flat = numbers(coordinates, len(coordinates))
        points = list(zip(flat[::2], flat[1::2], strict=True))
        if points[-1] == points[0]:
            points.pop()
        if len(set(points)) != len(points) or len(points) < 3 or is_polygon_self_intersecting(points):
            raise ValueError("Polygon has repeated or intersecting vertices.")
        xs, ys = zip(*points, strict=True)
        area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1], strict=True))) / 2
        x, y, w, h = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
        shape = {"points": [list(point) for point in points]}
        annotation_type = "polygon"
    else:
        x, y, w, h = numbers(row.get("bbox"), 4)
        area = w * h
        shape = dict(x=x, y=y, w=w, h=h)
        annotation_type = "box"
    if area <= 0 or w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > width or y + h > height:
        raise ValueError("Geometry is empty or extends outside the image.")
    return dict(project_class_id=class_id, annotation_type=annotation_type, coordinates=shape,
                bbox=dict(x=x, y=y, w=w, h=h), area=area)


def annotation_key(class_id, annotation_type, coordinates, bbox):
    if annotation_type == "polygon":
        points = coordinates.get("points", [])
        return class_id, annotation_type, tuple(
            (p["x"], p["y"]) if isinstance(p, dict) else tuple(p) for p in points
        )
    return class_id, annotation_type, tuple(bbox.get(key) for key in ("x", "y", "w", "h"))


def plan_coco(document, media, class_names, mapping):
    by_name = defaultdict(list)
    for item in media:
        by_name[filename(item.filename)].append(item)
    names = Counter(filename(image["file_name"]) for image in document["images"])
    classes = {str(row["id"]): row["name"] for row in document["categories"]}
    if set(mapping) - classes.keys() or any(value is not None and value not in class_names for value in mapping.values()):
        raise ValueError("Category mappings must reference active labels in this project.")
    destination = {}
    for key, name in classes.items():
        matches = [class_id for class_id, label in class_names.items() if label.casefold() == name.strip().casefold()]
        destination[key] = mapping.get(key, matches[0] if len(matches) == 1 else None)
    grouped = defaultdict(list)
    orphan_annotations = []
    image_ids = {row["id"] for row in document["images"]}
    for row in document["annotations"]:
        image_id = row.get("image_id")
        if type(image_id) is int and image_id in image_ids:
            grouped[image_id].append(row)
        else:
            orphan_annotations.append(row["id"])

    planned, images, revisions = [], [], {}
    for image in document["images"]:
        name = filename(image["file_name"])
        rows = grouped[image["id"]]
        candidates = by_name[name]
        asset = candidates[0] if len(candidates) == 1 and names[name] == 1 else None
        reason = None
        if names[name] > 1 or len(candidates) > 1:
            reason = "Filename is ambiguous across the COCO dataset or project."
        elif asset is None:
            reason = "Import this image into the project first."
        elif not asset.width or not asset.height or (image.get("width"), image.get("height")) != (asset.width, asset.height):
            reason = "COCO and stored image dimensions differ."
        report = dict(image_id=image["id"], filename=image["file_name"], media_id=asset.id if asset else None,
                      ready=0, duplicates=0, issues=[], reason=reason)
        images.append(report)
        if reason:
            report["issues"] = [dict(annotation_id=row["id"], reason=reason) for row in rows]
            continue
        revisions[asset.id] = annotation_revision(asset.annotations)
        existing = {
            annotation_key(row.project_class_id, row.annotation_type, row.coordinates, row.bbox)
            for row in asset.annotations
        }
        for row in rows:
            class_id = destination.get(str(row.get("category_id"))) if type(row.get("category_id")) is int else None
            try:
                if class_id is None:
                    raise ValueError("COCO category has no project label mapping.")
                fields = annotation_fields(row, asset.width, asset.height, class_id)
                key = annotation_key(class_id, fields["annotation_type"], fields["coordinates"], fields["bbox"])
            except ValueError as exc:
                report["issues"].append(dict(annotation_id=row["id"], reason=str(exc)))
                continue
            if key in existing:
                report["duplicates"] += 1
                continue
            existing.add(key)
            report["ready"] += 1
            planned.append((asset, fields))
    report = {
        "categories": [dict(id=key, name=name, class_id=destination[key]) for key, name in classes.items()],
        "images": images, "orphan_annotations": orphan_annotations, "ready": len(planned),
    }
    return report, planned, revisions


def plan_revision(content, report, revisions, class_names):
    digest = sha256(content)
    digest.update(json.dumps([report, revisions, class_names], sort_keys=True, separators=(",", ":")).encode())
    return digest.hexdigest()
