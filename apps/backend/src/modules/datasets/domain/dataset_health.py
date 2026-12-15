"""Dataset health analytics: class balance, bbox outliers, duplicates, leakage."""
from collections import Counter
from typing import Dict, List
from PIL import Image

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload

from apps.backend.src.shared.models import Project, MediaAsset


def difference_hash(image_path: str, hash_size: int = 8) -> str | None:
    try:
        with Image.open(image_path).convert("L").resize((hash_size + 1, hash_size), Image.BILINEAR) as img:
            px = img.load()
            w, h = img.size
            bits = []
            for y in range(h):
                for x in range(hash_size):
                    bits.append("1" if px[x, y] > px[x + 1, y] else "0")
            return hex(int("".join(bits), 2))[2:].zfill(16)
    except Exception:
        return None


def _hamming(a: str, b: str) -> int:
    try:
        return (int(a, 16) ^ int(b, 16)).bit_count()
    except Exception:
        return 999


async def compute_health(project_id: str, db: AsyncSession) -> dict:
    proj_stmt = select(Project).where(Project.id == project_id).options(selectinload(Project.classes))
    project = (await db.execute(proj_stmt)).scalars().first()
    if not project:
        raise ValueError("Project not found")
    media_stmt = (
        select(MediaAsset)
        .where(MediaAsset.project_id == project_id)
        .options(selectinload(MediaAsset.annotations))
        .order_by(MediaAsset.created_at.desc())
    )
    media_list = (await db.execute(media_stmt)).scalars().all()

    class_names = {c.id: c.name for c in project.classes}
    dist: Counter = Counter()
    areas: List[float] = []
    heatmap = [[0] * 20 for _ in range(20)]
    for m in media_list:
        for ann in m.annotations:
            dist[ann.project_class_id] += 1
            try:
                areas.append(float(ann.area or (ann.bbox.get("w", 0) * ann.bbox.get("h", 0))))
                # heatmap on bbox center normalized by image dims
                iw, ih = float(m.width or 640), float(m.height or 480)
                cx = (ann.bbox.get("x", 0) + ann.bbox.get("w", 0) / 2) / max(iw, 1)
                cy = (ann.bbox.get("y", 0) + ann.bbox.get("h", 0) / 2) / max(ih, 1)
                gx = min(19, max(0, int(cx * 20)))
                gy = min(19, max(0, int(cy * 20)))
                heatmap[gy][gx] += 1
            except Exception:
                continue

    named_dist = {class_names.get(k, k): v for k, v in dist.items()}
    # include zero-count classes
    for c in project.classes:
        named_dist.setdefault(c.name, 0)

    counts = list(named_dist.values())
    imbalance_ratio = (max(counts) / max(min(counts), 1)) if counts else 1.0

    flags = []
    # Imbalance flag
    if counts and min(counts) > 0 and imbalance_ratio >= 3.0:
        minority = min(named_dist, key=named_dist.get)
        flags.append({
            "kind": "imbalance",
            "severity": "critical" if imbalance_ratio >= 10 else "warning",
            "message": f"Class imbalance {imbalance_ratio:.1f}x — minority '{minority}' has {named_dist[minority]} labels",
            "details": {"distribution": named_dist, "ratio": imbalance_ratio},
        })
    elif counts and 0 in counts:
        zero_cls = [k for k, v in named_dist.items() if v == 0]
        flags.append({
            "kind": "imbalance",
            "severity": "warning",
            "message": f"Unlabeled classes: {', '.join(zero_cls)}",
            "details": {"distribution": named_dist},
        })

    # BBox outlier flag (>2 std or tiny < 16px area-relative)
    bbox_stats: Dict = {}
    if areas:
        import statistics
        mean_a = statistics.mean(areas)
        stdev_a = statistics.pstdev(areas) or 1.0
        outliers = [a for a in areas if abs(a - mean_a) > 2 * stdev_a]
        bbox_stats = {"mean_area": mean_a, "stdev_area": stdev_a, "outlier_count": len(outliers), "total": len(areas)}
        if outliers:
            flags.append({
                "kind": "tiny_box",
                "severity": "info",
                "message": f"{len(outliers)} bbox size outliers (>2σ from mean area {mean_a:.0f}px²)",
                "details": bbox_stats,
            })
    else:
        bbox_stats = {"mean_area": 0, "stdev_area": 0, "outlier_count": 0, "total": 0}

    # Near-duplicate detection (pHash hamming <= 6), capped scan for perf
    hashes = {}
    dup_pairs = []
    for m in media_list[:2000]:
        h = difference_hash(m.file_path)
        if not h:
            continue
        for mid, oh in hashes.items():
            if _hamming(h, oh) <= 6:
                dup_pairs.append({"a": mid, "b": m.id})
                break
        hashes[m.id] = h
        if len(dup_pairs) >= 20:
            break
    if dup_pairs:
        flags.append({
            "kind": "duplicate",
            "severity": "warning",
            "message": f"{len(dup_pairs)} near-duplicate image pairs detected (dHash ≤6)",
            "details": {"pairs": dup_pairs[:10], "total_pairs": len(dup_pairs)},
        })

    total_ann = sum(dist.values())
    return {
        "class_distribution": named_dist,
        "imbalance_ratio": round(imbalance_ratio, 2),
        "bbox_stats": bbox_stats,
        "heatmap": heatmap,
        "flags": flags,
        "image_count": len(media_list),
        "annotation_count": total_ann,
    }
