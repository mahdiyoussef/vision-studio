"""Dataset snapshot service: immutable versioned manifests built on export_coco."""
import hashlib
import json
import os
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func

from services.api.models import DatasetVersion, Project
from services.api.services.export_service import export_coco

STORAGE_DIR = os.path.abspath("./storage")
VERSIONS_DIR = os.path.join(STORAGE_DIR, "versions")
os.makedirs(VERSIONS_DIR, exist_ok=True)


def _canonical_hash(payload: dict) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


async def create_dataset_version(
    project_id: str,
    description: Optional[str],
    train_ratio: float,
    db: AsyncSession,
) -> DatasetVersion:
    stmt = select(Project).where(Project.id == project_id)
    res = await db.execute(stmt)
    project = res.scalars().first()
    if not project:
        raise ValueError("Project not found")

    coco = await export_coco(project_id, train_ratio, db)
    image_count = len(coco.get("images", []))
    annotation_count = len(coco.get("annotations", []))

    payload = {
        "info": {"description": coco.get("info", {}).get("description", "")},
        "categories": coco.get("categories", []),
        "images": [{k: im[k] for k in ("file_name", "width", "height") if k in im} for im in coco.get("images", [])],
        "annotations": coco.get("annotations", []),
        "train_ratio": train_ratio,
    }
    sha = _canonical_hash(payload)
    full_manifest = dict(coco)
    full_manifest["train_ratio"] = train_ratio

    # Idempotency: same hash -> return existing version instead of duplicating
    existing_stmt = select(DatasetVersion).where(
        DatasetVersion.project_id == project_id,
        DatasetVersion.sha256 == sha,
    )
    existing = (await db.execute(existing_stmt)).scalars().first()
    if existing:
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
    }


async def diff_dataset_versions(v1_id: str, v2_id: str, db: AsyncSession) -> dict:
    """Fetch both versions and compute their semantic diff."""
    v1 = await restore_dataset_version(v1_id, db)
    v2 = await restore_dataset_version(v2_id, db)
    diff = compute_dataset_diff(v1.manifest or {}, v2.manifest or {})
    return {
        "v1_id": v1.id,
        "v1_version": v1.version,
        "v2_id": v2.id,
        "v2_version": v2.version,
        **diff
    }

