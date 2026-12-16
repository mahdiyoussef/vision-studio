"""Measure a detection export on its run's immutable validation split."""

from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import file_digest
from math import isfinite
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np

from sqlalchemy import select

from apps.backend.src.shared.models import BenchmarkResult, ModelEvaluation
from apps.backend.src.shared.schemas import BenchmarkResultResponse
from apps.backend.src.modules.datasets.application import dataset_version_service
from apps.backend.src.modules.labeling.domain.annotation_linter import compute_box_iou
from apps.backend.src.modules.mlops.application.export_benchmark_service import export_model
from apps.backend.src.modules.datasets.application.dataset_snapshot_service import materialize_training_snapshot
from apps.backend.src.modules.datasets.domain.frozen_dataset import validate_training_snapshot
from apps.backend.src.modules.training.infrastructure.ml_execution import MLUnavailable

IOU_THRESHOLDS = tuple(i / 100 for i in range(50, 100, 5))
REVIEW_CONFIDENCE = 0.25
REVIEW_IOU = 0.5


@dataclass(frozen=True)
class Detection:
    category: int
    bbox: dict[str, float]
    confidence: float = 1.0
    polygons: list | None = None


def box(x: float, y: float, width: float, height: float) -> dict[str, float]:
    return {"x": x, "y": y, "w": width, "h": height}


def checksum(path: str | Path) -> str:
    with Path(path).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def match_box(prediction, labels, remaining, threshold):
    matches = [
        (compute_box_iou(prediction.bbox, labels[index].bbox), index)
        for index in remaining
    ]
    overlap, index = max(matches, default=(0, None))
    return index if overlap >= threshold else None


def precision_recall(ranked, labels, positive_count, threshold):
    remaining = {image_id: set(range(len(items))) for image_id, items in labels.items()}
    precision, recall = [], []
    hits = 0
    for rank, (image_id, prediction) in enumerate(ranked, start=1):
        image_labels = labels.get(image_id, [])
        available = remaining.get(image_id, set())
        index = match_box(prediction, image_labels, available, threshold)
        if index is not None:
            available.remove(index)
            hits += 1
        precision.append(hits / rank)
        recall.append(hits / positive_count)
    for index in range(len(precision) - 2, -1, -1):
        precision[index] = max(precision[index], precision[index + 1])
    samples = []
    for point in range(101):
        target = point / 100
        index = bisect_left(recall, target)
        samples.append({"recall": target, "precision": precision[index] if index < len(precision) else 0.0})
    return mean(point["precision"] for point in samples), samples


def _object_size_bin(area_px: float) -> str:
    """Classify an object by pixel area into small/medium/large bins."""
    if area_px < 32 ** 2:
        return "small"
    if area_px < 96 ** 2:
        return "medium"
    return "large"


def _bbox_area(bbox: dict[str, float]) -> float:
    return float(bbox.get("w", 0)) * float(bbox.get("h", 0))


def summarize_detections(classes, images, labels, predictions, evaluation_split="val"):
    labels_by_class = defaultdict(lambda: defaultdict(list))
    ranked_by_class = defaultdict(list)
    for image_id, boxes in labels.items():
        for label in boxes:
            labels_by_class[label.category][image_id].append(label)
    for image_id, detections in predictions.items():
        for detection in detections:
            ranked_by_class[detection.category].append((image_id, detection))

    ap50, ap_all, curves = [], [], {}
    for category, class_labels in labels_by_class.items():
        ranked = sorted(ranked_by_class[category], key=lambda item: -item[1].confidence)
        count = sum(map(len, class_labels.values()))
        for threshold in IOU_THRESHOLDS:
            ap, points = precision_recall(ranked, class_labels, count, threshold)
            ap_all.append(ap)
            if threshold == REVIEW_IOU:
                ap50.append(ap)
                curves[classes[category]] = {"auc": ap, "points": points}

    background = len(classes)
    matrix = [[0] * (background + 1) for _ in range(background + 1)]
    errors = []
    # Per-bin error tracking: object size and capture group (geography)
    size_bin_errors: dict[str, dict] = {
        "small": {"false_positives": Counter(), "misses": Counter(), "images": 0},
        "medium": {"false_positives": Counter(), "misses": Counter(), "images": 0},
        "large": {"false_positives": Counter(), "misses": Counter(), "images": 0},
    }
    group_errors: dict[str, dict] = {}

    for image in images:
        image_id = image["id"]
        image_labels = labels.get(image_id, [])
        remaining = set(range(len(image_labels)))
        false_positives, misses = Counter(), Counter()
        cg = image.get("capture_group") or "ungrouped"
        if cg not in group_errors:
            group_errors[cg] = {"false_positives": Counter(), "misses": Counter(), "images": 0}
        group_errors[cg]["images"] += 1

        for prediction in sorted(predictions.get(image_id, []), key=lambda item: -item.confidence):
            if prediction.confidence < REVIEW_CONFIDENCE:
                continue
            matched = match_box(prediction, image_labels, remaining, REVIEW_IOU)
            actual = background if matched is None else image_labels[matched].category
            matrix[actual][prediction.category] += 1
            if matched is not None:
                remaining.remove(matched)
            if actual != prediction.category:
                cls_name = classes[prediction.category]
                false_positives[cls_name] += 1
                size_bin = _object_size_bin(_bbox_area(prediction.bbox))
                size_bin_errors[size_bin]["false_positives"][cls_name] += 1
                group_errors[cg]["false_positives"][cls_name] += 1
                if matched is not None:
                    misses[classes[actual]] += 1
                    size_bin_errors[size_bin]["misses"][classes[actual]] += 1
                    group_errors[cg]["misses"][classes[actual]] += 1
        for index in remaining:
            actual = image_labels[index].category
            matrix[actual][background] += 1
            misses[classes[actual]] += 1
            # Use label bbox area for size bin
            label = image_labels[index]
            size_bin = _object_size_bin(_bbox_area(label.bbox))
            size_bin_errors[size_bin]["misses"][classes[actual]] += 1
            group_errors[cg]["misses"][classes[actual]] += 1
        if false_positives or misses:
            errors.append({
                "image_id": image_id,
                "media_id": image.get("media_id"),
                "filename": image["file_name"],
                "capture_group": cg,
                "false_positives": dict(false_positives),
                "misses": dict(misses),
            })

    # Convert Counter objects to plain dicts for JSON serialization
    size_bin_report = {}
    for bin_name, bin_data in size_bin_errors.items():
        size_bin_report[bin_name] = {
            "false_positives": dict(bin_data["false_positives"]),
            "misses": dict(bin_data["misses"]),
            "images": bin_data["images"],
        }
    group_report = {}
    for gname, gdata in group_errors.items():
        group_report[gname] = {
            "false_positives": dict(gdata["false_positives"]),
            "misses": dict(gdata["misses"]),
            "images": gdata["images"],
        }

    return {
        "map50": mean(ap50), "map50_95": mean(ap_all),
        "confusion": {
            "classes": classes, "matrix": [row[:-1] for row in matrix[:-1]],
            "background_row": matrix[-1][:-1], "background_col": [row[-1] for row in matrix[:-1]],
        },
        "curves": curves, "errors": errors, "validation_images": len(images),
        "evaluation_images": len(images), "evaluation_split": evaluation_split,
        "confidence_threshold": REVIEW_CONFIDENCE, "iou_threshold": REVIEW_IOU,
        "size_bin_errors": size_bin_report,
        "capture_group_errors": group_report,
    }


def predict_validation(artifact: Path, root: Path, images: list, classes: list, split="val", task_type: str = "detect"):
    try:
        import onnxruntime
        from ultralytics import YOLO
    except ImportError as error:
        raise MLUnavailable("Install Ultralytics, ONNX and ONNX Runtime to measure a benchmark.") from error
    if "CPUExecutionProvider" not in onnxruntime.get_available_providers():
        raise MLUnavailable("ONNX Runtime has no CPU execution provider.")

    def predict(image):
        source = root / "images" / split / f"{image['id']}{image['suffix']}"
        return model.predict(str(source), device="cpu", imgsz=640, conf=0.001, verbose=False)[0]

    try:
        model = YOLO(str(artifact), task=task_type)
        predict(images[0])  # Exclude runtime initialization and warm-up.
        predictions, latency = {}, []
        for image in images:
            start = perf_counter()
            result = predict(image)
            latency.append((perf_counter() - start) * 1000)
            if list(dict(sorted(result.names.items())).values()) != classes:
                raise ValueError("The exported model classes do not match the frozen dataset.")
            if task_type == "segment":
                # For segmentation, collect mask polygons and bounding boxes.
                detections = []
                if result.masks is not None and result.boxes is not None:
                    for det_box, mask in zip(result.boxes, result.masks):
                        x1, y1, x2, y2, confidence, category = det_box.data.tolist()[0]
                        if not all(map(isfinite, (x1, y1, x2, y2, confidence, category))):
                            raise ValueError("The model returned non-finite predictions.")
                        if int(category) != category or not 0 <= category < len(classes) or not 0 <= confidence <= 1:
                            raise ValueError("The model returned an invalid category or confidence.")
                        # Extract polygon points from mask
                        mask_data = mask.data[0].cpu().numpy() if hasattr(mask.data[0], 'cpu') else mask.data[0]
                        import cv2
                        contours, _ = cv2.findContours(
                            (mask_data > 0.5).astype(np.uint8),
                            cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE,
                        )
                        polygons = []
                        for contour in contours:
                            if cv2.contourArea(contour) >= 10:
                                pts = contour.reshape(-1, 2).tolist()
                                polygons.append([[float(p[0]), float(p[1])] for p in pts])
                        detections.append({
                            "category": int(category),
                            "bbox": box(x1, y1, x2 - x1, y2 - y1),
                            "confidence": confidence,
                            "polygons": polygons,
                        })
                else:
                    # Fallback to boxes only if no mask output
                    if result.boxes is None:
                        raise ValueError("The model returned no detection boxes.")
                    for x1, y1, x2, y2, confidence, category in result.boxes.data.tolist():
                        if not all(map(isfinite, (x1, y1, x2, y2, confidence, category))):
                            raise ValueError("The model returned non-finite predictions.")
                        if int(category) != category or not 0 <= category < len(classes) or not 0 <= confidence <= 1:
                            raise ValueError("The model returned an invalid category or confidence.")
                        detections.append(Detection(int(category), box(x1, y1, x2 - x1, y2 - y1), confidence))
                predictions[image["id"]] = detections
            else:
                if result.boxes is None:
                    raise ValueError("The exported detector returned no boxes.")
                detections = []
                for x1, y1, x2, y2, confidence, category in result.boxes.data.tolist():
                    if not all(map(isfinite, (x1, y1, x2, y2, confidence, category))):
                        raise ValueError("The detector returned non-finite predictions.")
                    if int(category) != category or not 0 <= category < len(classes) or not 0 <= confidence <= 1:
                        raise ValueError("The detector returned an invalid category or confidence.")
                    detections.append(Detection(int(category), box(x1, y1, x2 - x1, y2 - y1), confidence))
                predictions[image["id"]] = detections
    except Exception as error:
        raise MLUnavailable("CPU ONNX evaluation failed. Check the exported model and validation data.") from error
    return predictions, mean(latency), f"ONNX Runtime {onnxruntime.__version__} (CPU)"


def evaluate_checkpoint(checkpoint, manifest, manifest_sha, benchmark_id, evaluation_split="val", task_type: str = "detect"):
    validate_training_snapshot(manifest, manifest_sha)
    if evaluation_split not in {"val", "holdout"}:
        raise ValueError("Evaluation supports the validation or reserved holdout split.")
    if evaluation_split == "holdout" and not manifest.get("holdout_ratio", 0):
        raise ValueError("The frozen dataset has no reserved holdout. Create a holdout snapshot and retrain.")
    images = [image for image in manifest["images"] if image["split"] == evaluation_split]
    validation_ids = {image["id"] for image in images}
    classes = [category["name"] for category in manifest["categories"]]
    category_ids = {category["id"]: index for index, category in enumerate(manifest["categories"])}
    labels = defaultdict(list)
    for annotation in manifest["annotations"]:
        if annotation["image_id"] in validation_ids:
            det = Detection(category_ids[annotation["category_id"]], box(*annotation["bbox"]))
            if task_type == "segment":
                det.polygons = annotation.get("segmentation", [])
            labels[annotation["image_id"]].append(det)
    if not labels:
        raise ValueError(f"The frozen {evaluation_split} split needs at least one labeled object.")

    checkpoint_sha = checksum(checkpoint)
    artifact = None
    try:
        with TemporaryDirectory(prefix="visionstudio-evaluation-") as directory:
            root = Path(directory)
            materialize_training_snapshot(
                manifest, manifest_sha, dataset_version_service.SNAPSHOT_BLOBS, root,
                include_holdout=evaluation_split == "holdout",
            )
            record = export_model(checkpoint, f"benchmark-{benchmark_id}", "onnx")
            artifact = Path(record["path"])
            artifact_sha = checksum(artifact)
            predict_kwargs = {"task_type": task_type} if task_type != "detect" else {}
            if evaluation_split != "val":
                predict_kwargs["split"] = evaluation_split
            predictions, latency, runtime = predict_validation(
                artifact, root, images, classes, **predict_kwargs,
            )
            if checkpoint_sha != checksum(checkpoint) or artifact_sha != checksum(artifact):
                raise ValueError("The checkpoint or export changed during evaluation. Run the benchmark again.")
            report = summarize_detections(classes, images, labels, predictions, evaluation_split)
        report.update(runtime=runtime, latency_ms=latency, size_mb=record["size_mb"])
        return {
            "dataset_sha256": manifest_sha, "checkpoint_sha256": checkpoint_sha,
            "artifact_sha256": artifact_sha, "artifact_path": str(artifact), "report": report,
        }
    except Exception:
        if artifact is not None:
            artifact.unlink(missing_ok=True)
        raise


async def evaluations_for_run(db, run_id):
    result = await db.execute(
        select(BenchmarkResult, ModelEvaluation)
        .join(ModelEvaluation, ModelEvaluation.benchmark_id == BenchmarkResult.id)
        .where(BenchmarkResult.training_run_id == run_id)
        .order_by(BenchmarkResult.created_at.desc(), BenchmarkResult.id.desc()),
    )
    return result.all()


def benchmark_response(result, evaluation):
    response = BenchmarkResultResponse.model_validate(result)
    if evaluation is None:
        return response
    return response.model_copy(update={
        "measurement_status": "measured",
        "dataset_sha256": evaluation.dataset_sha256,
        "validation_images": evaluation.report["validation_images"],
        "evaluation_images": evaluation.report.get("evaluation_images", evaluation.report["validation_images"]),
        "evaluation_split": evaluation.report.get("evaluation_split", "val"),
        "dataset_version_id": evaluation.report.get("dataset_version_id"),
        "runtime": evaluation.report["runtime"],
    })


def artifacts_match(checkpoint, evaluation):
    try:
        return (
            checksum(checkpoint) == evaluation.checkpoint_sha256
            and checksum(evaluation.artifact_path) == evaluation.artifact_sha256
        )
    except OSError:
        return False


def _index_image_errors(errors: list[dict]) -> dict[tuple[str, str], dict]:
    indexed: dict[tuple[str, str], dict] = {}
    for entry in errors:
        key = (str(entry.get("image_id", "")), entry.get("filename", ""))
        indexed[key] = entry
    return indexed


def compare_evaluations(baseline: ModelEvaluation, candidate: ModelEvaluation) -> dict:
    """Compare two measured ModelEvaluation records on identical frozen inputs."""
    base_report = baseline.report or {}
    cand_report = candidate.report or {}

    if baseline.dataset_sha256 != candidate.dataset_sha256:
        raise ValueError("Cannot compare models evaluated on different frozen datasets.")
    if base_report.get("evaluation_split", "val") != cand_report.get("evaluation_split", "val"):
        raise ValueError("Cannot compare evaluations from different dataset splits.")
    if (
        base_report.get("confidence_threshold") != cand_report.get("confidence_threshold")
        or base_report.get("iou_threshold") != cand_report.get("iou_threshold")
    ):
        raise ValueError("Cannot compare evaluations with different confidence or IoU thresholds.")
    if base_report.get("runtime") != cand_report.get("runtime"):
        raise ValueError("Cannot compare evaluations run on different runtimes.")

    base_errors = _index_image_errors(base_report.get("errors", []))
    cand_errors = _index_image_errors(cand_report.get("errors", []))

    fixed_misses, new_misses = [], []
    fixed_false_positives, new_false_positives = [], []

    for key in sorted(set(base_errors) | set(cand_errors)):
        b_entry = base_errors.get(key, {})
        c_entry = cand_errors.get(key, {})
        meta = {
            "image_id": b_entry.get("image_id", c_entry.get("image_id")),
            "media_id": b_entry.get("media_id", c_entry.get("media_id")),
            "filename": b_entry.get("filename", c_entry.get("filename")),
        }

        b_misses = b_entry.get("misses", {})
        c_misses = c_entry.get("misses", {})
        for cls_name in sorted(set(b_misses) | set(c_misses)):
            b_cnt, c_cnt = int(b_misses.get(cls_name, 0)), int(c_misses.get(cls_name, 0))
            if c_cnt < b_cnt:
                fixed_misses.append({**meta, "class_name": cls_name, "baseline_count": b_cnt, "candidate_count": c_cnt})
            elif c_cnt > b_cnt:
                new_misses.append({**meta, "class_name": cls_name, "baseline_count": b_cnt, "candidate_count": c_cnt})

        b_fps = b_entry.get("false_positives", {})
        c_fps = c_entry.get("false_positives", {})
        for cls_name in sorted(set(b_fps) | set(c_fps)):
            b_cnt, c_cnt = int(b_fps.get(cls_name, 0)), int(c_fps.get(cls_name, 0))
            if c_cnt < b_cnt:
                fixed_false_positives.append({**meta, "class_name": cls_name, "baseline_count": b_cnt, "candidate_count": c_cnt})
            elif c_cnt > b_cnt:
                new_false_positives.append({**meta, "class_name": cls_name, "baseline_count": b_cnt, "candidate_count": c_cnt})

    return {
        "dataset_sha256": baseline.dataset_sha256,
        "evaluation_split": base_report.get("evaluation_split", "val"),
        "evaluation_images": base_report.get("evaluation_images", base_report.get("validation_images", 0)),
        "confidence_threshold": base_report.get("confidence_threshold"),
        "iou_threshold": base_report.get("iou_threshold"),
        "runtime": base_report.get("runtime"),
        "baseline_benchmark_id": baseline.benchmark_id,
        "candidate_benchmark_id": candidate.benchmark_id,
        "deltas": {
            "map50": round(float(cand_report.get("map50", 0.0)) - float(base_report.get("map50", 0.0)), 6),
            "map50_95": round(float(cand_report.get("map50_95", 0.0)) - float(base_report.get("map50_95", 0.0)), 6),
            "latency_ms": round(float(cand_report.get("latency_ms", 0.0)) - float(base_report.get("latency_ms", 0.0)), 4),
            "size_mb": round(float(cand_report.get("size_mb", 0.0)) - float(base_report.get("size_mb", 0.0)), 4),
        },
        "changes": {
            "fixed_misses": fixed_misses,
            "new_misses": new_misses,
            "fixed_false_positives": fixed_false_positives,
            "new_false_positives": new_false_positives,
        },
    }
