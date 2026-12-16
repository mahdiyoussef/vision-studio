"""Dataset snapshot service: immutable versioned manifests built on export_coco."""
import asyncio
import json
import os
from pathlib import Path
from typing import Optional
import hashlib

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func, update

from apps.backend.src.shared.models import DatasetVersion, Project
from apps.backend.src.modules.datasets.application.export_service import export_coco
from apps.backend.src.modules.datasets.domain.frozen_dataset import SUPPORTED_FORMATS, manifest_hash
from apps.backend.src.modules.datasets.application.dataset_snapshot_service import freeze_dataset

STORAGE_DIR = os.path.abspath("./storage")
VERSIONS_DIR = os.path.join(STORAGE_DIR, "versions")
os.makedirs(VERSIONS_DIR, exist_ok=True)


SNAPSHOT_BLOBS = Path(VERSIONS_DIR, "images")


def filter_dataset_slice(manifest: dict, filters: dict) -> list[str]:
    categories = {
        row["id"]: row["name"].casefold()
        for row in manifest.get("categories", [])
    }
    selected = set()
    split = filters.get("split")
    capture_group = (filters.get("capture_group") or "").casefold() or None
    class_names = {str(name).casefold() for name in filters.get("class_names", [])}
    object_size = filters.get("object_size")

    annotations_by_image = {}
    for annotation in manifest.get("annotations", []):
        image_id = annotation.get("image_id")
        annotations_by_image.setdefault(image_id, []).append(annotation)

    for image in manifest.get("images", []):
        if split and image.get("split") != split:
            continue
        if capture_group and str(image.get("capture_group") or "").casefold() != capture_group:
            continue
        annotations = annotations_by_image.get(image.get("id"), [])
        if class_names:
            labels = {categories.get(annotation.get("category_id"), "") for annotation in annotations}
            if not labels.intersection(class_names):
                continue
        if object_size:
            areas = []
            for annotation in annotations:
                if isinstance(annotation.get("area"), (int, float)):
                    areas.append(float(annotation["area"]))
                elif isinstance(annotation.get("bbox"), list) and len(annotation["bbox"]) == 4:
                    areas.append(abs(float(annotation["bbox"][2]) * float(annotation["bbox"][3])))
            if object_size == "small":
                matches = any(area < 32 ** 2 for area in areas)
            elif object_size == "medium":
                matches = any(32 ** 2 <= area < 96 ** 2 for area in areas)
            else:
                matches = any(area >= 96 ** 2 for area in areas)
            if not matches:
                continue
        media_id = image.get("media_id")
        if media_id:
            selected.add(media_id)
    return sorted(selected)


def dataset_slice_hash(dataset_version_id: str, filters: dict, media_ids: list[str]) -> str:
    canonical = json.dumps(
        [dataset_version_id, filters, sorted(media_ids)],
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


async def create_dataset_version(
    project_id: str,
    description: Optional[str],
    train_ratio: float,
    db: AsyncSession,
    holdout_ratio: float = 0.0,
) -> DatasetVersion:
    stmt = select(Project).where(Project.id == project_id)
    res = await db.execute(stmt)
    project = res.scalars().first()
    if not project:
        raise ValueError("Project not found")

    coco = await export_coco(project_id, train_ratio, db, training_snapshot=True)
    full_manifest = await asyncio.to_thread(freeze_dataset, coco, train_ratio, SNAPSHOT_BLOBS, holdout_ratio)
    sha = manifest_hash(full_manifest)
    image_count = len(full_manifest["images"])
    annotation_count = len(full_manifest["annotations"])

    # Serialize publication without holding a writer lock during image copies.
    await db.execute(update(Project).where(Project.id == project_id).values(updated_at=Project.updated_at))
    # Idempotency: same hash -> return existing version instead of duplicating
    existing_stmt = select(DatasetVersion).where(
        DatasetVersion.project_id == project_id,
        DatasetVersion.sha256 == sha,
    )
    existing = (await db.execute(existing_stmt)).scalars().first()
    if existing:
        await db.commit()
        return existing

    max_v_stmt = select(func.max(DatasetVersion.version)).where(
        DatasetVersion.project_id == project_id
    )
    max_v = (await db.execute(max_v_stmt)).scalar() or 0

    version_row = DatasetVersion(
        project_id=project_id,
        version=int(max_v) + 1,
        description=description,
        manifest=full_manifest,
        sha256=sha,
        image_count=image_count,
        annotation_count=annotation_count,
        train_ratio=train_ratio,
        holdout_ratio=holdout_ratio,
    )
    db.add(version_row)
    await db.commit()
    await db.refresh(version_row)

    # Persist manifest to disk for audit (DB keeps queryable copy)
    try:
        manifest_path = os.path.join(VERSIONS_DIR, f"{version_row.id}.json")
        with open(manifest_path, "w") as f:
            json.dump(full_manifest, f)
        version_row.manifest_path = manifest_path
        await db.commit()
        await db.refresh(version_row)
    except Exception:
        pass

    return version_row


async def restore_dataset_version(version_id: str, db: AsyncSession) -> DatasetVersion:
    """Restore is metadata-level: returns the snapshot so training can pin it.

    Full destructive restore (deleting current labels) is intentionally NOT
    automatic — callers must explicitly re-import via the COCO payload.
    This keeps restore safe for the single-user desktop v1.
    """
    stmt = select(DatasetVersion).where(DatasetVersion.id == version_id)
    res = await db.execute(stmt)
    row = res.scalars().first()
    if not row:
        raise ValueError("Dataset version not found")
    return row


def _stable_snapshot_rows(manifest: dict):
    images = {row["media_id"]: row for row in manifest.get("images", []) if row.get("media_id")}
    ids = {row["id"]: media_id for media_id, row in images.items()}
    categories = {row["id"]: row["name"] for row in manifest.get("categories", [])}
    annotations: dict[str, dict] = {media_id: {} for media_id in images}
    for row in manifest.get("annotations", []):
        media_id = ids.get(row["image_id"])
        if media_id and row.get("annotation_id"):
            annotations[media_id][row["annotation_id"]] = {
                "label": categories.get(row["category_id"], "Unknown"),
                **{key: row.get(key) for key in ("bbox", "segmentation", "area")},
            }
    return images, annotations


def _image_differences(before: dict, after: dict) -> list[dict]:
    if before.get("format") not in SUPPORTED_FORMATS or after.get("format") not in SUPPORTED_FORMATS:
        return []
    old_images, old_annotations = _stable_snapshot_rows(before)
    new_images, new_annotations = _stable_snapshot_rows(after)
    changes = []
    for image_id in sorted(old_images.keys() | new_images.keys()):
        old = old_images.get(image_id)
        new = new_images.get(image_id)
        reasons = []
        if old is None:
            reasons.append("Image added")
        elif new is None:
            reasons.append("Image removed")
        else:
            if old["sha256"] != new["sha256"]:
                reasons.append("Pixels changed")
            if old["split"] != new["split"]:
                reasons.append("Split changed")
            if old.get("capture_group") != new.get("capture_group"):
                reasons.append("Capture group changed")
            if old["file_name"] != new["file_name"]:
                reasons.append("Renamed")
        previous = old_annotations.get(image_id, {})
        current = new_annotations.get(image_id, {})
        labels = []
        for annotation_id in sorted(previous.keys() | current.keys()):
            old_label = previous.get(annotation_id)
            new_label = current.get(annotation_id)
            if old_label != new_label:
                labels.append({
                    "id": annotation_id, "label": (new_label or old_label)["label"],
                    "change": "added" if old_label is None else "removed" if new_label is None else "edited",
                })
        if reasons or labels:
            changes.append({
                "media_id": image_id, "filename": (new or old)["file_name"], "available_in_newer_version": new is not None,
                "reasons": reasons, "annotations": labels,
            })
    return sorted(changes, key=lambda item: (item["filename"], item["media_id"]))


def compute_dataset_diff(manifest1: dict, manifest2: dict) -> dict:
    """Computes semantic delta between two COCO dataset manifests."""
    imgs1 = {im.get("id"): im.get("file_name") for im in manifest1.get("images", [])}
    imgs2 = {im.get("id"): im.get("file_name") for im in manifest2.get("images", [])}

    files1 = set(f for f in imgs1.values() if f)
    files2 = set(f for f in imgs2.values() if f)

    added_images = sorted(list(files2 - files1))
    removed_images = sorted(list(files1 - files2))
    common_files = list(files1 & files2)

    cats1 = {c["id"]: c["name"] for c in manifest1.get("categories", [])}
    cats2 = {c["id"]: c["name"] for c in manifest2.get("categories", [])}

    anns1 = manifest1.get("annotations", [])
    anns2 = manifest2.get("annotations", [])

    # Class distribution shift
    dist1: dict = {}
    for a in anns1:
        cname = cats1.get(a.get("category_id"), "unknown")
        dist1[cname] = dist1.get(cname, 0) + 1

    dist2: dict = {}
    for a in anns2:
        cname = cats2.get(a.get("category_id"), "unknown")
        dist2[cname] = dist2.get(cname, 0) + 1

    all_classes = sorted(set(dist1.keys()) | set(dist2.keys()))
    class_deltas = {c: dist2.get(c, 0) - dist1.get(c, 0) for c in all_classes}

    return {
        "added_images": added_images,
        "removed_images": removed_images,
        "common_images_count": len(common_files),
        "total_annotations_v1": len(anns1),
        "total_annotations_v2": len(anns2),
        "annotations_delta": len(anns2) - len(anns1),
        "class_distribution_deltas": class_deltas,
        "changed_images": _image_differences(manifest1, manifest2),
    }


async def diff_dataset_versions(v1_id: str, v2_id: str, db: AsyncSession) -> dict:
    """Fetch both versions and compute their semantic diff."""
    v1 = await restore_dataset_version(v1_id, db)
    v2 = await restore_dataset_version(v2_id, db)
    if v1.project_id != v2.project_id:
        raise ValueError("Select two versions from the same project.")
    diff = compute_dataset_diff(v1.manifest or {}, v2.manifest or {})
    return {
        "v1_id": v1.id,
        "v1_version": v1.version,
        "v2_id": v2.id,
        "v2_version": v2.version,
        **diff
    }


def build_dataset_datasheet(version: DatasetVersion, project: Project | None = None) -> dict:
    """Generate a deterministic datasheet report from an immutable DatasetVersion snapshot."""
    manifest = version.manifest or {}
    images = manifest.get("images", [])
    annotations = manifest.get("annotations", [])
    categories = {c.get("id"): c.get("name", "unknown") for c in manifest.get("categories", [])}

    split_counts: dict[str, int] = {"train": 0, "val": 0, "holdout": 0}
    capture_groups: set[str] = set()
    licenses: set[str] = set()
    for img in images:
        split = img.get("split", "train")
        split_counts[split] = split_counts.get(split, 0) + 1
        if img.get("capture_group"):
            capture_groups.add(str(img["capture_group"]))
        lineage = img.get("source_lineage") or {}
        if isinstance(lineage, dict) and lineage.get("license"):
            licenses.add(str(lineage["license"]))

    if manifest.get("license"):
        licenses.add(str(manifest["license"]))

    class_distribution: dict[str, int] = {name: 0 for name in categories.values()}
    for ann in annotations:
        cname = categories.get(ann.get("category_id"), "unknown")
        class_distribution[cname] = class_distribution.get(cname, 0) + 1

    intended_use = manifest.get("intended_use") or (project.description if project and project.description else None)
    missing_release_metadata: list[str] = []
    if not licenses:
        missing_release_metadata.append("license")
    if not intended_use:
        missing_release_metadata.append("intended_use")

    return {
        "version_id": version.id,
        "version": version.version,
        "sha256": version.sha256,
        "format": manifest.get("format"),
        "project_id": version.project_id,
        "project_name": project.name if project else None,
        "task_type": project.task_type if project else None,
        "total_images": len(images),
        "total_annotations": len(annotations),
        "split_counts": split_counts,
        "split_ratios": {
            "train_ratio": manifest.get("train_ratio"),
            "holdout_ratio": manifest.get("holdout_ratio", 0.0),
        },
        "capture_group_count": len(capture_groups),
        "class_distribution": dict(sorted(class_distribution.items())),
        "licenses": sorted(licenses),
        "intended_use": intended_use,
        "missing_release_metadata": missing_release_metadata,
        "release_ready": len(missing_release_metadata) == 0,
    }
