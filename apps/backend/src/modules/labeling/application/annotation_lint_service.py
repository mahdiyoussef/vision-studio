import asyncio
from typing import Any

from apps.backend.src.modules.labeling.domain.annotation_linter import (
    RULE_VERSION,
    compute_box_iou,
    geometry_signature,
    lint_single_annotation,
)
from apps.backend.src.modules.labeling.domain.annotation_state import OBJECT_SHAPES
from apps.backend.src.modules.labeling.infrastructure.annotation_lint_storage import (
    find_near_duplicates,
    load_lint_inputs,
    prepare_lint_flags,
)
from apps.backend.src.shared.models import Annotation, LintFlagRecord
from sqlalchemy.ext.asyncio import AsyncSession


async def run_project_linter(project_id: str, db: AsyncSession) -> dict[str, Any]:
    task_type, media_list, geo_refs, geo_metadata = await load_lint_inputs(project_id, db)
    similar = await asyncio.to_thread(find_near_duplicates, media_list)
    dismissed = await prepare_lint_flags(project_id, db)

    flags = []
    dismissed_count = 0

    def record(ann: Annotation, rule: str, severity: str, message: str, matching: Annotation | None = None):
        nonlocal dismissed_count
        signature = geometry_signature(rule, (ann, matching) if matching else (ann,))
        if signature in dismissed:
            dismissed_count += 1
            return
        flag = LintFlagRecord(
            project_id=project_id, media_id=ann.media_id, annotation_id=ann.id, rule=rule,
            severity=severity, message=message, rule_version=RULE_VERSION, issue_signature=signature,
        )
        db.add(flag)
        flags.append(flag)

    for media in media_list:
        annotations = sorted(media.annotations, key=lambda ann: ann.id)
        if media.id in geo_refs:
            metadata = geo_metadata.get(media.id) or {}
            crs = metadata.get("crs") or metadata.get("srs") or metadata.get("epsg")
            if not crs:
                record_for_media = next((ann for ann in annotations), None)
                if record_for_media:
                    record(record_for_media, "GEOAI_CRS_UNDECLARED", "warning",
                           "Georeferenced image does not declare a CRS. Spatial splits and raster inference may compare incompatible coordinates.")
        for i, ann in enumerate(annotations):
            for rule, severity, message in lint_single_annotation(ann, media):
                record(ann, rule, severity, message)
            if task_type == "segmentation" and ann.annotation_type not in {"polygon", "circle"}:
                record(ann, "SEGMENTATION_NON_MASK_GEOMETRY", "warning",
                       f"{ann.annotation_type} geometry is not an instance mask; use polygon or circle geometry for segmentation.")
            if ann.annotation_type not in OBJECT_SHAPES:
                continue
            for other in annotations[i + 1:]:
                if other.annotation_type not in OBJECT_SHAPES or ann.project_class_id != other.project_class_id or not ann.bbox or not other.bbox:
                    continue
                if not all(key in ann.bbox and key in other.bbox for key in ("x", "y", "w", "h")):
                    continue
                overlap = compute_box_iou(ann.bbox, other.bbox)
                if overlap >= 0.90:
                    record(ann, "DUPLICATE_BOX", "error", f"Duplicate annotation with IoU={overlap:.2f}.", other)
    await db.commit()
    return {
        "project_id": project_id, "total_annotations_scanned": sum(len(media.annotations) for media in media_list),
        "total_flags": len(flags), "flags": flags, "similar_images": similar, "dismissed_count": dismissed_count,
    }
