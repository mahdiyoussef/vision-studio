"""Frozen dataset manifest and split rules."""

import hashlib
import json
from collections import defaultdict


FORMAT_V1 = "visionstudio.frozen-dataset.v1"
FORMAT = "visionstudio.frozen-dataset.v2"
SUPPORTED_FORMATS = {FORMAT_V1, FORMAT}
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

# Task types that the frozen dataset can represent.
TASK_DETECTION = "detection"
TASK_SEGMENTATION = "segmentation"
SUPPORTED_TASKS = {TASK_DETECTION, TASK_SEGMENTATION}
_TASK_ALIASES = {
    "detect": TASK_DETECTION,
    "detection": TASK_DETECTION,
    "segment": TASK_SEGMENTATION,
    "segmentation": TASK_SEGMENTATION,
}


def normalize_task_type(task_type: str) -> str:
    normalized = _TASK_ALIASES.get(task_type)
    if normalized is None:
        raise ValueError(f"Unsupported task type '{task_type}'. Supported: {sorted(SUPPORTED_TASKS)}.")
    return normalized


def format_yolo_seg(class_index: int, segmentation: list[float], width: int, height: int) -> str:
    """Format a single polygon as a YOLO-seg label line.

    YOLO-seg format: class_id x1 y1 x2 y2 ... xn yn (all normalized 0-1).
    """
    pts = " ".join(f"{x / width:.6f} {y / height:.6f}" for x, y in segmentation)
    return f"{class_index} {pts}\n"


def polygon_to_points(annotation: dict) -> list[list[float]]:
    """Extract polygon points from a COCO-style annotation's segmentation field.

    Returns a list of [x, y] point pairs, or [] if no polygon data exists.
    """
    segmentation = annotation.get("segmentation", [])
    if not segmentation:
        return []
    # COCO segmentation can be a list of polygons (list of lists of points)
    # or a RLE dict. We only handle polygon lists here.
    if isinstance(segmentation, list) and len(segmentation) > 0:
        first = segmentation[0]
        if isinstance(first, list) and len(first) >= 6:  # at least 3 points
            points = []
            for i in range(0, len(first), 2):
                points.append([first[i], first[i + 1]])
            return points
    return []


def manifest_hash(manifest: dict) -> str:
    contents = {key: value for key, value in manifest.items() if key != "info"}
    payload = json.dumps(contents, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _capture_groups(images: list[dict]) -> list[list[int]]:
    """Connect explicit sequences and identical bytes, including transitive matches."""
    parents = list(range(len(images)))
    seen: dict[tuple[str, str], int] = {}

    def root(index: int) -> int:
        while index != parents[index]:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    for i, image in enumerate(images):
        keys = [("sha256", image["sha256"])]
        if image.get("capture_group"):
            keys.append(("group", image["capture_group"].casefold()))
        for key in keys:
            previous = seen.setdefault(key, i)
            parents[root(i)] = root(previous)

    groups: dict[int, list[int]] = defaultdict(list)
    for i in range(len(images)):
        groups[root(i)].append(i)
    return sorted(groups.values(), key=lambda group: min(images[i]["sha256"] for i in group))


def _split_group_counts(group_count: int, train_ratio: float, holdout_ratio: float) -> tuple[int, int, int]:
    val_ratio = 1 - train_ratio - holdout_ratio
    ratios = (train_ratio, val_ratio, holdout_ratio)
    ideals = [group_count * ratio for ratio in ratios]
    counts = [max(1, int(ideal)) for ideal in ideals]
    while sum(counts) > group_count:
        candidates = [index for index, count in enumerate(counts) if count > 1]
        index = max(candidates, key=lambda item: (counts[item] - ideals[item], -item))
        counts[index] -= 1
    while sum(counts) < group_count:
        index = max(range(3), key=lambda item: (ideals[item] - counts[item], -item))
        counts[index] += 1
    return counts[0], counts[1], counts[2]


def validate_training_snapshot(manifest: dict, sha256: str):
    manifest_format = manifest.get("format")
    if manifest_format not in SUPPORTED_FORMATS:
        raise ValueError("This dataset version has no frozen images. Create a new dataset version before training.")
    if manifest_hash(manifest) != sha256:
        raise ValueError("The frozen dataset manifest failed its integrity check.")
    images = manifest["images"]
    if images and all("sha256" in image for image in images) and any(
        len({images[index]["split"] for index in group}) > 1 for group in _capture_groups(images)
    ):
        raise ValueError("Identical image bytes and capture groups must remain in a single split.")
    expected_splits = {"train", "val"}
    if manifest_format == FORMAT and manifest.get("holdout_ratio", 0):
        holdout_ratio = manifest["holdout_ratio"]
        train_ratio = manifest.get("train_ratio")
        if (
            isinstance(holdout_ratio, bool) or not isinstance(holdout_ratio, (int, float))
            or isinstance(train_ratio, bool) or not isinstance(train_ratio, (int, float))
            or holdout_ratio <= 0 or train_ratio <= 0 or train_ratio + holdout_ratio >= 1
        ):
            raise ValueError("The frozen dataset split ratios are invalid.")
        expected_splits.add("holdout")
    if {image["split"] for image in manifest["images"]} != expected_splits:
        raise ValueError("Add images from at least two distinct capture groups and create a new dataset version.")
