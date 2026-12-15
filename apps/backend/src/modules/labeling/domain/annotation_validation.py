from math import hypot, isclose, isfinite, pi

from apps.backend.src.modules.datasets.application.export_service import is_polygon_self_intersecting

BOX_KEYS = ("x", "y", "w", "h")
MAX_POLYGON_VERTICES_PER_WRITE = 12_000
POINT_COUNTS = {
    "point": (1, 1), "line": (2, 2), "circle": (2, 2), "polyline": (2, 512), "polygon": (3, 512),
}


def check_polygon_budget(polygons):
    """Bound the total work before checking individual polygons for intersections."""
    if sum(len(points) for points in polygons if isinstance(points, list)) > MAX_POLYGON_VERTICES_PER_WRITE:
        raise ValueError("A request can contain at most 12,000 polygon vertices.")


def coordinates(values):
    if any(type(value) not in (float, int) or abs(value) > 10**9 or not isfinite(value) for value in values):
        raise ValueError("Geometry values must be finite image coordinates.")
    return [float(value) for value in values]


def box_geometry(value, *, allow_flat=False):
    if not isinstance(value, dict) or value.keys() != set(BOX_KEYS):
        raise ValueError("A box requires x, y, w, and h.")
    x, y, width, height = coordinates([value[key] for key in BOX_KEYS])
    if width < 0 or height < 0 or (not allow_flat and (width == 0 or height == 0)):
        raise ValueError("Box width and height must be positive.")
    return dict(x=x, y=y, w=width, h=height)


def point_geometry(shape_type, vertices):
    minimum, maximum = POINT_COUNTS[shape_type]
    if not isinstance(vertices, list) or not minimum <= len(vertices) <= maximum:
        count = str(minimum) if minimum == maximum else f"{minimum}–{maximum}"
        raise ValueError(f"Provide {count} points for a {shape_type}.")
    points = []
    for vertex in vertices:
        if isinstance(vertex, dict) and vertex.keys() == {"x", "y"}:
            vertex = [vertex["x"], vertex["y"]]
        if not isinstance(vertex, (list, tuple)) or len(vertex) != 2:
            raise ValueError("Shape points must be image coordinate pairs.")
        points.append(tuple(coordinates(vertex)))
    if any(first == second for first, second in zip(points, points[1:])):
        raise ValueError("Consecutive points must be different.")
    xs, ys = zip(*points, strict=True)
    x, y = min(xs), min(ys)
    bbox = dict(x=x, y=y, w=max(xs) - x, h=max(ys) - y)
    area = 0.0
    if shape_type == "polygon":
        if len(set(points)) != len(points) or is_polygon_self_intersecting(points):
            raise ValueError("A polygon cannot have repeated or self-intersecting vertices.")
        area = abs(sum(
            (first[0] - x) * (second[1] - y) - (second[0] - x) * (first[1] - y)
            for first, second in zip(points, points[1:] + points[:1], strict=True)
        )) / 2
        if area <= 0:
            raise ValueError("Polygon area must be positive.")
    elif shape_type == "circle":
        (cx, cy), (edge_x, edge_y) = points
        radius = hypot(edge_x - cx, edge_y - cy)
        bbox = dict(x=cx - radius, y=cy - radius, w=2 * radius, h=2 * radius)
        area = pi * radius**2
    return {"coordinates": {"points": [list(point) for point in points]}, "bbox": bbox, "area": area}


def validated_annotation(annotation, image_width, image_height):
    shape_type = annotation.annotation_type
    submitted_box = box_geometry(annotation.bbox, allow_flat=shape_type in {"point", "line", "polyline"})
    if shape_type == "box":
        bbox = box_geometry(annotation.coordinates)
        geometry = {"coordinates": dict(bbox), "bbox": bbox, "area": bbox["w"] * bbox["h"]}
    else:
        if annotation.coordinates.keys() != {"points"}:
            raise ValueError("Shape geometry requires points.")
        geometry = point_geometry(shape_type, annotation.coordinates["points"])
        bbox = geometry["bbox"]
    if any(not isclose(submitted_box[key], bbox[key], rel_tol=1e-7, abs_tol=1e-6) for key in BOX_KEYS):
        raise ValueError("The bounding box does not match the annotation coordinates.")
    if bbox["x"] < -1e-6 or bbox["y"] < -1e-6 or (
        image_width is not None and bbox["x"] + bbox["w"] > image_width + 1e-6
    ) or (image_height is not None and bbox["y"] + bbox["h"] > image_height + 1e-6):
        raise ValueError("The annotation extends outside the image.")
    return geometry
