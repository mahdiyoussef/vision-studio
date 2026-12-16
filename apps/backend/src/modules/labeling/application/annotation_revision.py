from collections.abc import Iterable

from apps.backend.src.shared.models import Annotation
from apps.backend.src.shared.schemas import AnnotationResponse
from apps.backend.src.modules.labeling.domain.annotation_state import hash_annotation_snapshot


def annotation_revision(rows: Iterable[Annotation]) -> str:
    payload = [
        AnnotationResponse.model_validate(row).model_dump(mode="json")
        for row in sorted(rows, key=lambda row: row.id)
    ]
    return hash_annotation_snapshot(payload)
