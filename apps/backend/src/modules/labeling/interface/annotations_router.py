import json
import uuid
from typing import Annotated, List
from xml.etree.ElementTree import ParseError

from apps.backend.src.database.session import get_db
from apps.backend.src.modules.labeling.application.annotation_revision import annotation_revision
from apps.backend.src.modules.labeling.domain.annotation_state import OBJECT_SHAPES
from apps.backend.src.modules.labeling.domain.annotation_validation import (
    check_polygon_budget,
    validated_annotation,
)
from apps.backend.src.modules.labeling.infrastructure.annotation_state_queries import (
    annotation_rows,
    lock_annotation_image,
)
from apps.backend.src.shared.models import (
    Annotation,
    AnnotationReviewSubmission,
    MediaAsset,
    Project,
    ProjectClass,
)
from apps.backend.src.shared.schemas import (
    AnnotationResponse,
    AnnotationSave,
    IAAReportRequest,
    IAAReportResponse,
    SamPredictRequest,
    SamPredictResponse,
    VideoPropagateRequest,
    VideoPropagateResponse,
)
from fastapi import (
    APIRouter,
    Body,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Response,
    UploadFile,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

router = APIRouter(tags=["Media & Annotations"])
imports_router = APIRouter(tags=["Media & Annotations"])
assist_router = APIRouter(tags=["Media & Annotations"])
agreement_router = APIRouter(tags=["Media & Annotations"])


@router.get("/media/{media_id}/annotations", response_model=List[AnnotationResponse])
async def get_media_annotations(media_id: str, response: Response, db: AsyncSession = Depends(get_db)):
    rows = await annotation_rows(media_id, db)
    response.headers["ETag"] = annotation_revision(rows)
    return rows


@router.post("/media/{media_id}/annotations", response_model=List[AnnotationResponse])
async def save_media_annotations(
    media_id: str,
    annotations_in: Annotated[List[AnnotationSave], Body(max_length=3000)],
    response: Response,
    db: AsyncSession = Depends(get_db),
    if_match: str | None = Header(default=None),
):
    try:
        check_polygon_budget(ann.coordinates.get("points") for ann in annotations_in if ann.annotation_type == "polygon")
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    try:
        media = await lock_annotation_image(media_id, db)
        if not media:
            raise HTTPException(status_code=404, detail="Media asset not found")
        previous = {row.id: row for row in media.annotations}
        if if_match is not None and if_match != annotation_revision(previous.values()):
            raise HTTPException(status_code=412, detail="Annotations changed since you opened this image.")

        ids = [ann.id for ann in annotations_in if ann.id is not None]
        if len(set(ids)) != len(ids) or any(annotation_id not in previous for annotation_id in ids):
            raise HTTPException(status_code=400, detail="Annotation IDs must be unique and belong to this image.")
        class_ids = set(await db.scalars(select(ProjectClass.id).where(ProjectClass.project_id == media.project_id)))
        geometries = []
        for index, ann in enumerate(annotations_in):
            if ann.project_class_id not in class_ids:
                raise HTTPException(status_code=400, detail="Annotation classes must belong to this project.")
            try:
                geometries.append(validated_annotation(ann, media.width, media.height))
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=f"Annotation {index + 1}. {exc}") from exc

        for annotation_id in previous.keys() - set(ids):
            await db.delete(previous[annotation_id])
        saved = []
        for ann, geometry in zip(annotations_in, geometries, strict=True):
            fields = {**ann.model_dump(exclude={"id"}), **geometry}
            if ann.id is None:
                row = Annotation(media_id=media_id, **fields)
                db.add(row)
            else:
                row = previous[ann.id]
                for field, value in fields.items():
                    setattr(row, field, value)
            saved.append(row)
        media.annotation_status = "completed" if saved else "unannotated"
        await db.flush()
        # Use the stored representation so a save and the next read return the
        # same revision, including on databases that normalize timestamps.
        stored = {row.id: row for row in await annotation_rows(media_id, db)}
        result = [AnnotationResponse.model_validate(stored[row.id]) for row in saved]
        response.headers["ETag"] = annotation_revision(stored.values())
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return result


@router.get("/media/{media_id}/annotations/labelme")
async def get_labelme_annotations(media_id: str, db: AsyncSession = Depends(get_db)):
    from apps.backend.src.modules.media.application.annotation_import_service import LABELME_SHAPES

    media = await db.get(MediaAsset, media_id)
    if media is None:
        raise HTTPException(404, "Media asset not found.")
    if not media.width or not media.height:
        raise HTTPException(422, "Image dimensions are unavailable.")
    labels = dict((await db.execute(select(ProjectClass.id, ProjectClass.name).where(
        ProjectClass.project_id == media.project_id,
    ))).all())
    shape_names = {stored: external for external, stored in LABELME_SHAPES.items()}
    shapes = []
    for row in await annotation_rows(media_id, db):
        if row.annotation_type == "box":
            x, y, width, height = (row.bbox[key] for key in ("x", "y", "w", "h"))
            points = [[x, y], [x + width, y + height]]
        else:
            points = [[point["x"], point["y"]] if isinstance(point, dict) else point
                      for point in row.coordinates["points"]]
        shapes.append({
            "label": labels[row.project_class_id], "shape_type": shape_names[row.annotation_type],
            "points": points, "flags": {}, "group_id": None,
        })
    return {
        "version": "5.0.0", "flags": {}, "shapes": shapes, "imageData": None,
        "imagePath": media.filename.replace("\\", "/").rsplit("/", 1)[-1],
        "imageWidth": media.width, "imageHeight": media.height,
    }


@imports_router.post("/projects/{project_id}/media/{media_id}/import-annotations/preview")
async def preview_media_annotations(
    project_id: str,
    media_id: str,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    from apps.backend.src.modules.media.application.annotation_import_service import (
        preview_external_annotations,
    )

    limit = 16 * 1024**2
    content_bytes = await file.read(limit + 1)
    if len(content_bytes) > limit:
        raise HTTPException(413, "Choose an annotation file no larger than 16 MiB.")
    try:
        raw_text = content_bytes.decode("utf-8-sig")
        report = await preview_external_annotations(project_id, media_id, raw_text, db)
        report["revision"] = annotation_revision(await annotation_rows(media_id, db))
        return report
    except HTTPException:
        await db.rollback()
        raise
    except (UnicodeError, ParseError, KeyError, AttributeError, ValueError, TypeError, ArithmeticError, RecursionError) as exc:
        await db.rollback()
        raise HTTPException(422, "The file contains invalid or unsupported annotations. Check its format, labels, and geometry.") from exc


@imports_router.post("/projects/{project_id}/media/{media_id}/import-annotations")
async def import_media_annotations(
    project_id: str,
    media_id: str,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    mapping: str = Form("{}"),
    revision: str | None = Form(None),
):
    """Import external annotations (Pascal VOC XML, CVAT XML, LabelMe JSON) into a media asset."""
    from apps.backend.src.modules.media.application.annotation_import_service import (
        import_annotations_to_media,
    )

    limit = 16 * 1024**2
    content_bytes = await file.read(limit + 1)
    if len(content_bytes) > limit:
        raise HTTPException(413, "Choose an annotation file no larger than 16 MiB.")

    try:
        raw_text = content_bytes.decode("utf-8-sig")
        destinations = json.loads(mapping)
        if not isinstance(destinations, dict) or any(
            value is not None and not isinstance(value, str)
            for value in destinations.values()
        ):
            raise ValueError("Map each external label to a project label or skip it.")
        if revision is not None:
            current_revision = annotation_revision(await annotation_rows(media_id, db))
            if revision != current_revision:
                raise HTTPException(409, "Annotations changed after the import preview. Preview the file again.")
        count, new_classes = await import_annotations_to_media(
            project_id=project_id,
            media_id=media_id,
            raw_content=raw_text,
            db=db,
            mapping=destinations if mapping != "{}" else None,
        )
        return {
            "status": "success",
            "imported_annotations": count,
            "new_classes_created": new_classes,
        }
    except HTTPException:
        await db.rollback()
        raise
    except (UnicodeError, ParseError, KeyError, AttributeError, ValueError, TypeError, ArithmeticError, RecursionError) as exc:
        await db.rollback()
        raise HTTPException(422, "The file contains invalid or unsupported annotations. Check its format, labels, and geometry.") from exc


@assist_router.post("/media/{media_id}/sam/predict", response_model=SamPredictResponse)
async def predict_sam_mask(
    media_id: str,
    body: SamPredictRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Computes an interactive segmentation mask from positive/negative prompt points
    and/or bounding box hints, simplifying to clean polygon contours.
    """
    from apps.backend.src.modules.labeling.application.sam_service import predict_sam

    media = (await db.execute(select(MediaAsset).where(MediaAsset.id == media_id))).scalars().first()
    if not media:
        raise HTTPException(status_code=404, detail="Media asset not found")

    try:
        result = predict_sam(
            image_path=media.file_path,
            points=body.points,
            labels=body.labels,
            box_hint=body.box_hint,
            tolerance=body.tolerance,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return SamPredictResponse(**result)


@assist_router.post("/media/video/{media_id}/propagate", response_model=VideoPropagateResponse)
async def propagate_video_annotations(
    media_id: str,
    body: VideoPropagateRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Propagates keyframe annotations across sequential frames using local object tracking (CSRT/ByteTrack).
    """
    from apps.backend.src.modules.labeling.application.video_tracking_service import (
        VideoTrackingService,
    )

    media = (await db.execute(select(MediaAsset).where(MediaAsset.id == media_id))).scalars().first()
    if not media:
        raise HTTPException(status_code=404, detail="Media asset not found")

    annots_stmt = select(Annotation).where(Annotation.media_id == media_id)
    all_annots = (await db.execute(annots_stmt)).scalars().all()
    source_annots = [
        {"id": a.id, "bbox": a.bbox, "project_class_id": a.project_class_id}
        for a in all_annots
        if a.annotation_type in OBJECT_SHAPES and (not body.annotation_ids or a.id in body.annotation_ids)
    ]
    tracker = VideoTrackingService(tracker_type=body.tracker)
    propagated = tracker.propagate_boxes(
        start_frame=body.start_frame,
        end_frame=body.end_frame,
        source_annotations=source_annots,
    )

    return VideoPropagateResponse(
        task_id=str(uuid.uuid4()),
        propagated_count=len(propagated),
        annotations=propagated,
    )


@agreement_router.post("/projects/{project_id}/iaa-report", response_model=IAAReportResponse)
async def compute_iaa_report(
    project_id: str,
    body: IAAReportRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Computes Cohen's Kappa classification agreement and pairwise detection IoU agreement
    across annotators on the project dataset.
    """
    from apps.backend.src.modules.labeling.application.iaa_service import IAAService

    proj = (await db.execute(select(Project).where(Project.id == project_id))).scalars().first()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")

    iaa = IAAService()
    submissions = (await db.scalars(
        select(AnnotationReviewSubmission)
        .where(
            AnnotationReviewSubmission.project_id == project_id,
            AnnotationReviewSubmission.reviewer_name.in_([body.annotator_a, body.annotator_b]),
        )
        .order_by(AnnotationReviewSubmission.media_id, AnnotationReviewSubmission.created_at)
    )).all()
    by_media_reviewer = {}
    for submission in submissions:
        by_media_reviewer.setdefault(submission.media_id, {})[submission.reviewer_name] = submission

    rater_a = []
    rater_b = []
    det_stats = {"mean_iou": 0.0, "match_rate": 0.0, "matched_pairs": 0}
    contested = []
    compared = 0
    for media_id, reviewers in by_media_reviewer.items():
        if body.annotator_a not in reviewers or body.annotator_b not in reviewers:
            continue
        compared += 1
        first = reviewers[body.annotator_a].annotations
        second = reviewers[body.annotator_b].annotations
        classes_a = [row.get("project_class_id") or "" for row in first]
        classes_b = [row.get("project_class_id") or "" for row in second]
        rater_a.extend(classes_a or [""])
        rater_b.extend(classes_b or [""])
        current = iaa.compute_pairwise_detection_agreement(
            [{"bbox": row["bbox"]} for row in first if isinstance(row.get("bbox"), dict)],
            [{"bbox": row["bbox"]} for row in second if isinstance(row.get("bbox"), dict)],
            iou_threshold=body.iou_threshold,
        )
        det_stats["matched_pairs"] += current["matched_pairs"]
        det_stats["mean_iou"] = (
            det_stats["mean_iou"] * (compared - 1) + current["mean_iou"]
        ) / compared
        det_stats["match_rate"] = (
            det_stats["match_rate"] * (compared - 1) + current["match_rate"]
        ) / compared
        if current["match_rate"] < 0.75:
            contested.append({
                "sample_id": media_id,
                "agreement_score": current["match_rate"],
                "reason": f"{current['unmatched_a']} vs {current['unmatched_b']} unmatched annotations",
            })

    kappa = iaa.compute_cohens_kappa(rater_a, rater_b)
    det_stats["mean_iou"] = round(det_stats["mean_iou"], 4)
    det_stats["match_rate"] = round(det_stats["match_rate"], 4)

    return IAAReportResponse(
        project_id=project_id,
        cohens_kappa=kappa,
        mean_box_iou=det_stats["mean_iou"],
        match_rate=det_stats["match_rate"],
        total_comparisons=compared,
        most_contested=sorted(contested, key=lambda row: row["agreement_score"])[:20],
    )
