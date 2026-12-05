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

from sqlalchemy import select

from services.api.models import BenchmarkResult, ModelEvaluation
from services.api.schemas import BenchmarkResultResponse
from services.api.services import dataset_version_service
from services.api.services.annotation_linter import compute_box_iou
from services.api.services.export_benchmark_service import export_model
from services.api.services.frozen_dataset import materialize_training_snapshot, validate_training_snapshot
from services.api.services.ml_execution import MLUnavailable

IOU_THRESHOLDS = tuple(i / 100 for i in range(50, 100, 5))
REVIEW_CONFIDENCE = 0.25
REVIEW_IOU = 0.5


@dataclass(frozen=True)
class Detection:
    category: int
    bbox: dict[str, float]
    confidence: float = 1.0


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
    for image in images:
        image_id = image["id"]
        image_labels = labels.get(image_id, [])
        remaining = set(range(len(image_labels)))
        false_positives, misses = Counter(), Counter()
        for prediction in sorted(predictions[image_id], key=lambda item: -item.confidence):
            if prediction.confidence < REVIEW_CONFIDENCE:
                continue
            matched = match_box(prediction, image_labels, remaining, REVIEW_IOU)
            actual = background if matched is None else image_labels[matched].category
            matrix[actual][prediction.category] += 1
            if matched is not None:
                remaining.remove(matched)
            if actual != prediction.category:
                false_positives[classes[prediction.category]] += 1
                if matched is not None:
                    misses[classes[actual]] += 1
        for index in remaining:
            actual = image_labels[index].category
            matrix[actual][background] += 1
            misses[classes[actual]] += 1
        if false_positives or misses:
            errors.append({
                "image_id": image_id,
                "media_id": image.get("media_id"),
                "filename": image["file_name"],
                "false_positives": dict(false_positives),
                "misses": dict(misses),
            })
    return {
        "map50": mean(ap50), "map50_95": mean(ap_all),
        "confusion": {
            "classes": classes, "matrix": [row[:-1] for row in matrix[:-1]],
            "background_row": matrix[-1][:-1], "background_col": [row[-1] for row in matrix[:-1]],
        },
        "curves": curves, "errors": errors, "validation_images": len(images),
        "evaluation_images": len(images), "evaluation_split": evaluation_split,
        "confidence_threshold": REVIEW_CONFIDENCE, "iou_threshold": REVIEW_IOU,
    }


def predict_validation(artifact: Path, root: Path, images: list, classes: list, split="val"):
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
        model = YOLO(str(artifact), task="detect")
        predict(images[0])  # Exclude runtime initialization and warm-up.
        predictions, latency = {}, []
        for image in images:
            start = perf_counter()
            result = predict(image)
            latency.append((perf_counter() - start) * 1000)
            if list(dict(sorted(result.names.items())).values()) != classes or result.boxes is None:
                raise ValueError("The exported detector classes do not match the frozen dataset.")
            detections = []
            for x1, y1, x2, y2, confidence, category in result.boxes.data.tolist():
                if not all(map(isfinite, (x1, y1, x2, y2, confidence, category))):
                    raise ValueError("The detector returned non-finite predictions.")
                if int(category) != category or not 0 <= category < len(classes) or not 0 <= confidence <= 1:
                    raise ValueError("The detector returned an invalid category or confidence.")
                detections.append(Detection(int(category), box(x1, y1, x2 - x1, y2 - y1), confidence))
            predictions[image["id"]] = detections
    except Exception as error:
        raise MLUnavailable("CPU ONNX evaluation failed. Check the exported detector and validation data.") from error
    return predictions, mean(latency), f"ONNX Runtime {onnxruntime.__version__} (CPU)"


def evaluate_checkpoint(checkpoint, manifest, manifest_sha, benchmark_id, evaluation_split="val"):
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
            labels[annotation["image_id"]].append(
                Detection(category_ids[annotation["category_id"]], box(*annotation["bbox"])),
            )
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
            if evaluation_split == "val":
                predictions, latency, runtime = predict_validation(artifact, root, images, classes)
            else:
                predictions, latency, runtime = predict_validation(
                    artifact, root, images, classes, split=evaluation_split,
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
