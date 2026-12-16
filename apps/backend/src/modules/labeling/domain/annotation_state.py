"""Shape constants and revision digest rules."""

import hashlib
import json

OBJECT_SHAPES = frozenset({"box", "polygon", "circle"})


def hash_annotation_snapshot(payload: list[dict]) -> str:
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return f'"{digest}"'
