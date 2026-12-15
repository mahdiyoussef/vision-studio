"""Capture and materialize the exact dataset used by a real training run."""

import hashlib
import json
import os
import re
from collections import defaultdict
from pathlib import Path
from tempfile import NamedTemporaryFile

import yaml
from apps.backend.src.modules.datasets.application.export_service import format_yolo_box

FORMAT_V1 = "visionstudio.frozen-dataset.v1"
FORMAT = "visionstudio.frozen-dataset.v2"
SUPPORTED_FORMATS = {FORMAT_V1, FORMAT}
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
BLOCK_SIZE = 1024 * 1024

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


def _copy_hash(source, target) -> str:
    digest = hashlib.sha256()
    while chunk := source.read(BLOCK_SIZE):
        digest.update(chunk)
        target.write(chunk)
    return digest.hexdigest()


def _preserve_image(source: Path, blobs: Path) -> str:
    temporary = None
    try:
        with source.open("rb") as image, NamedTemporaryFile(dir=blobs, prefix=".capture-", delete=False) as staging:
            temporary = Path(staging.name)
            checksum = _copy_hash(image, staging)
            if not staging.tell():
                raise ValueError(f"{source.name} is empty.")
            staging.flush()
            os.fsync(staging.fileno())
        os.replace(temporary, blobs / checksum)
        return checksum
    except OSError as error:
        raise ValueError(f"Could not preserve {source.name} for the dataset snapshot.") from error
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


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


def freeze_dataset(coco: dict, train_ratio: float, blobs: Path, holdout_ratio: float = 0.0) -> dict:
    if not 0 < train_ratio < 1 or not 0 <= holdout_ratio < 1 or train_ratio + holdout_ratio >= 1:
        raise ValueError("The training and holdout ratios must leave a non-empty validation split.")
    blobs.mkdir(parents=True, exist_ok=True)
    images = []
    for item in coco["images"]:
        image = {key: value for key, value in item.items() if key != "source_path"}
        suffix = Path(image["file_name"]).suffix.lower()
        if suffix not in IMAGE_SUFFIXES:
            raise ValueError(f"{image['file_name']} has an unsupported image extension.")
        images.append({
            **image,
            "sha256": _preserve_image(Path(item["source_path"]), blobs),
            "suffix": suffix,
        })

    groups = _capture_groups(images)
    if holdout_ratio:
        if len(groups) < 3:
            raise ValueError("A reserved holdout requires at least three distinct capture groups.")
        train_count, val_count, _ = _split_group_counts(len(groups), train_ratio, holdout_ratio)
    else:
        train_count = min(len(groups) - 1, max(1, int(len(groups) * train_ratio))) if len(groups) > 1 else len(groups)
        val_count = len(groups) - train_count
    for index, group in enumerate(groups):
        split = "train" if index < train_count else "val" if index < train_count + val_count else "holdout"
        for image_index in group:
            images[image_index]["split"] = split
    return {
        **coco, "format": FORMAT, "train_ratio": train_ratio, "holdout_ratio": holdout_ratio, "images": images,
    }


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


def _augment_training_image(location: Path, annotations: list[dict], checksum: str, recipe: dict):
    import numpy as np
    from PIL import Image
    from apps.backend.src.modules.augmentation.application.augmentation_service import build_albumentations_pipeline

    seed_key = f"{recipe['seed']}:{checksum}".encode()
    seed = int.from_bytes(hashlib.sha256(seed_key).digest()[:4], "big")
    pipeline = build_albumentations_pipeline(recipe["pipeline_spec"], seed=seed, strict=True)
    with Image.open(location) as image:
        pixels = np.array(image.convert("RGB"))

    # Detect whether annotations are segmentation (polygon) or detection (box).
    has_polygons = any(
        ann.get("segmentation") or ann.get("annotation_type") in {"polygon", "circle"}
        for ann in annotations
    )

    if has_polygons:
        # Use keypoints for polygon vertex augmentation.
        all_keypoints: list[list[float]] = []
        keypoint_meta: list[tuple[int, int]] = []  # (annotation_index, point_index)
        for ann_index, ann in enumerate(annotations):
            points = polygon_to_points(ann)
            for pt_index, pt in enumerate(points):
                all_keypoints.append([pt[0], pt[1]])
                keypoint_meta.append((ann_index, pt_index))

        transformed = pipeline(
            image=pixels,
            keypoints=all_keypoints if all_keypoints else [],
        )
        pixels = transformed["image"]
        out = Image.fromarray(pixels)
        destination = location.with_suffix(".png")
        out.save(destination)
        if destination != location:
            location.unlink()

        # Rebuild per-annotation polygons from transformed keypoints.
        result_polygons: dict[int, list[list[float]]] = {i: [] for i in range(len(annotations))}
        transformed_keypoints = transformed.get("keypoints", [])
        for (ann_index, pt_index), pt in zip(keypoint_meta, transformed_keypoints):
            result_polygons[ann_index].append([float(pt[0]), float(pt[1])])

        width, height = out.width, out.height
        boxes = []
        for ann_index, ann in enumerate(annotations):
            poly = result_polygons.get(ann_index, [])
            if not poly:
                # Fallback to bbox if polygon was lost.
                bbox = ann.get("bbox", {})
                boxes.append((ann["category_id"], [bbox.get("x", 0), bbox.get("y", 0),
                                                     bbox.get("w", 0), bbox.get("h", 0)]))
            else:
                boxes.append((ann["category_id"], poly))
        return width, height, boxes
    else:
        bboxes = [[x, y, x + w, y + h] for x, y, w, h in (ann["bbox"] for ann in annotations)]
        transformed = pipeline(image=pixels, bboxes=bboxes, category_ids=[ann["category_id"] for ann in annotations])
        pixels = transformed["image"]
        out = Image.fromarray(pixels)
        destination = location.with_suffix(".png")
        out.save(destination)
        if destination != location:
            location.unlink()
        boxes = [
            [float(x), float(y), float(x2 - x), float(y2 - y)]
            for x, y, x2, y2 in transformed["bboxes"]
        ]
        return out.width, out.height, list(zip(transformed["category_ids"], boxes, strict=True))


def materialize_training_snapshot(
    manifest: dict, sha256: str, blobs: Path, destination: Path, recipe: dict | None = None,
    include_holdout: bool = False, task_type: str = TASK_DETECTION,
) -> Path:
    task_type = normalize_task_type(task_type)
    validate_training_snapshot(manifest, sha256)
    if recipe is not None:
        from albumentations import __version__ as augmentation_version

        if recipe["albumentations_version"] != augmentation_version:
            raise ValueError(f"Install Albumentations {recipe['albumentations_version']} to reproduce this recipe.")
    class_ids = {cls["id"]: index for index, cls in enumerate(manifest["categories"])}
    labels = defaultdict(list)
    for annotation in manifest["annotations"]:
        labels[annotation["image_id"]].append(annotation)

    has_holdout = "holdout" in {image["split"] for image in manifest["images"]}
    splits = ("train", "val", "holdout") if include_holdout and has_holdout else ("train", "val")
    for split in splits:
        (destination / "images" / split).mkdir(parents=True, exist_ok=True)
        (destination / "labels" / split).mkdir(parents=True, exist_ok=True)

    for image in manifest["images"]:
        if image["split"] == "holdout" and not include_holdout:
            continue
        checksum = image["sha256"]
        if not re.fullmatch(r"[0-9a-f]{64}", checksum) or image["suffix"] not in IMAGE_SUFFIXES:
            raise ValueError("The snapshot contains an invalid image reference.")
        filename = f"{int(image['id'])}{image['suffix']}"
        location = destination / "images" / image["split"] / filename
        try:
            with (blobs / checksum).open("rb") as source, location.open("wb") as target:
                actual = _copy_hash(source, target)
        except OSError as error:
            raise ValueError(f"The frozen image {image['file_name']} could not be materialized.") from error
        if actual != checksum:
            raise ValueError(f"The frozen image {image['file_name']} failed its integrity check.")
        image_annotations = labels[image["id"]]
        if recipe is not None and image["split"] == "train":
            try:
                width, height, boxes = _augment_training_image(location, image_annotations, checksum, recipe)
            except (OSError, ValueError) as error:
                raise ValueError(f"Could not apply the pinned recipe to {image['file_name']}. {error}") from error
        else:
            width, height = image["width"], image["height"]
            boxes = [(ann["category_id"], ann) for ann in image_annotations]

        lines = []
        for class_id, ann_or_box in boxes:
            if task_type == TASK_SEGMENTATION:
                if isinstance(ann_or_box, dict):
                    points = polygon_to_points(ann_or_box)
                    if points:
                        lines.append(format_yolo_seg(class_ids[class_id], points, width, height))
                    else:
                        bbox = ann_or_box.get("bbox", [0.0, 0.0, 0.0, 0.0])
                        box = bbox if isinstance(bbox, (list, tuple)) else [
                            bbox.get("x", 0.0), bbox.get("y", 0.0), bbox.get("w", 0.0), bbox.get("h", 0.0)
                        ]
                        lines.append(format_yolo_box(class_ids[class_id], box, width, height))
                elif isinstance(ann_or_box, (list, tuple)) and ann_or_box and isinstance(ann_or_box[0], (list, tuple)):
                    lines.append(format_yolo_seg(class_ids[class_id], ann_or_box, width, height))
                else:
                    lines.append(format_yolo_box(class_ids[class_id], ann_or_box, width, height))
            else:
                box = ann_or_box["bbox"] if isinstance(ann_or_box, dict) else ann_or_box
                lines.append(format_yolo_box(class_ids[class_id], box, width, height))
        label = destination / "labels" / image["split"] / f"{int(image['id'])}.txt"
        label.write_text("".join(lines), encoding="utf-8")

    data_yaml = destination / "data.yaml"
    data_config = {
        "path": str(destination.resolve()),
        "train": "images/train",
        "val": "images/val",
        "names": {index: cls["name"] for index, cls in enumerate(manifest["categories"])},
    }
    if include_holdout and has_holdout:
        data_config["test"] = "images/holdout"
    data_yaml.write_text(yaml.safe_dump(data_config), encoding="utf-8")
    return data_yaml
