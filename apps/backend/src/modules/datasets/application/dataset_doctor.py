"""Find candidate duplicates and audit split assignments without editing a dataset version."""

from collections import Counter, defaultdict

from apps.backend.src.modules.datasets.infrastructure.image_similarity import difference_hash

SCAN_LIMIT = 2000
PAIR_LIMIT = 80
MAX_DISTANCE = 6


def dataset_findings(
    images: list[dict],
    labels: dict[str, str],
    manifest: dict | None,
    scan_limit: int = SCAN_LIMIT,
) -> dict:
    snapshot_rows = {row.get("media_id"): row for row in (manifest or {}).get("images", []) if row.get("media_id")}
    by_id = {image["id"]: image for image in images}
    pairs = {}
    hashes = {}
    grouped = defaultdict(list)
    counts = Counter()
    missing = []

    def split(image_id):
        return snapshot_rows.get(image_id, {}).get("split")

    def add_pair(left, right, reason, distance=None):
        a, b = sorted((left, right))
        previous = pairs.get((a, b))
        if previous is None:
            left_split, right_split = split(a), split(b)
            previous = {
                "a": a, "b": b, "reasons": [], "distance": None,
                "leakage": bool(left_split and right_split and left_split != right_split),
            }
            pairs[a, b] = previous
        if reason not in previous["reasons"]:
            previous["reasons"].append(reason)
        if distance is not None:
            previous["distance"] = distance

    for image in images:
        counts.update(image["annotations"])
        if not image["annotations"] and image["annotation_status"] != "completed":
            missing.append(image["id"])
        if image["capture_group"]:
            grouped["group", image["capture_group"].casefold()].append(image["id"])
        stamped = snapshot_rows.get(image["id"], {})
        if stamped.get("sha256"):
            grouped["exact", stamped["sha256"]].append(image["id"])

    for (reason, _), group in grouped.items():
        by_split = {}
        for image_id in group:
            assignment = split(image_id)
            if assignment:
                by_split.setdefault(assignment, image_id)
        if len(by_split) > 1:
            first, *others = by_split.values()
            for other in others:
                add_pair(first, other, reason)

    # Report a closest match per image and separately retain its closest cross-split match.
    # This keeps long runs of adjacent frames from generating quadratically many rows.
    ordered = sorted(images, key=lambda row: (row["id"] not in snapshot_rows, row["id"]))
    for image in ordered[:scan_limit]:
        hash_text = difference_hash(image["file_path"])
        if hash_text is None:
            continue
        image_id = image["id"]
        capture_group = (image["capture_group"] or "").casefold()
        assignment = split(image_id)
        code = int(hash_text, 16)
        nearest = []
        leaking = []
        for candidate, previous_hash in hashes.items():
            distance = (code ^ previous_hash).bit_count()
            if distance > MAX_DISTANCE:
                continue
            prior_group = (by_id[candidate]["capture_group"] or "").casefold()
            if assignment and split(candidate) and assignment != split(candidate):
                leaking.append((distance, candidate))
            elif not capture_group or capture_group != prior_group:
                nearest.append((distance, candidate))
        for matches in (nearest, leaking):
            if matches:
                distance, candidate = min(matches)
                add_pair(image_id, candidate, "visual", distance)
        hashes[image_id] = code

    candidates = sorted(pairs.values(), key=lambda row: (
        not row["leakage"], row["distance"] if row["distance"] is not None else -1, row["a"], row["b"],
    ))
    listed_ids = {image_id for row in candidates[:PAIR_LIMIT] for image_id in (row["a"], row["b"])} | set(missing[:PAIR_LIMIT])
    return {
        "images": [{
            "id": image_id, "filename": by_id[image_id]["filename"], "capture_group": by_id[image_id]["capture_group"],
            "split": split(image_id),
        } for image_id in sorted(listed_ids)],
        "class_counts": [{"label": name, "count": counts[label_id]} for label_id, name in labels.items()],
        "missing": missing[:PAIR_LIMIT],
        "missing_count": len(missing),
        "pairs": candidates[:PAIR_LIMIT],
        "pair_count": len(candidates),
        "leakage_count": sum(row["leakage"] for row in candidates),
        "scanned": len(hashes),
        "image_count": len(images),
    }
