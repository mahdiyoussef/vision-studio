from typing import List

from apps.backend.src.database.session import get_db
from apps.backend.src.modules.labeling.application.annotation_revision import annotation_revision
from apps.backend.src.modules.labeling.domain.annotation_validation import validated_annotation
from apps.backend.src.modules.labeling.infrastructure.annotation_state_queries import (
    annotation_rows,
    latest_review_decisions,
    lock_annotation_image,
)
from apps.backend.src.shared.models import (
    Annotation,
    AnnotationAdjudication,
    AnnotationReviewAssignment,
    AnnotationReviewDecision,
    AnnotationReviewSubmission,
    MediaAsset,
    Project,
    ProjectClass,
    ReviewRecord,
)
from apps.backend.src.shared.schemas import (
    AnnotationCreate,
    ReviewAdjudicationCreate,
    ReviewAssignmentCreate,
    ReviewAssignmentResponse,
    ReviewDecisionResponse,
    ReviewResponse,
    ReviewStatusUpdateRequest,
    ReviewSubmissionCreate,
    ReviewSubmissionResponse,
)
from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

router = APIRouter(tags=["Media & Annotations"])


def _review_response(media: MediaAsset, review: ReviewRecord | None, decision: AnnotationReviewDecision | None):
    if review is None:
        return ReviewResponse(
            id=f"pending:{media.id}", project_id=media.project_id, media_id=media.id,
            status="pending", reviewer_name="Lead Reviewer", created_at=media.created_at, updated_at=media.created_at,
        )
    current = decision is not None and decision.annotation_revision == annotation_revision(media.annotations)
    result = ReviewResponse.model_validate(review)
    result.needs_review = result.status != "approved" or not current
    if result.status == "approved" and not current:
        result.status = "pending"
    return result


@router.post("/projects/{project_id}/media/{media_id}/review", response_model=ReviewResponse)
async def submit_or_update_media_review(
    project_id: str,
    media_id: str,
    body: ReviewStatusUpdateRequest,
    db: AsyncSession = Depends(get_db),
    if_match: str | None = Header(default=None),
):
    try:
        media = await lock_annotation_image(media_id, db)
        if not media or media.project_id != project_id:
            raise HTTPException(status_code=404, detail="Media asset not found")
        revision = annotation_revision(media.annotations)
        if if_match is not None and if_match != revision:
            raise HTTPException(status_code=412, detail="The annotations changed. Reload the image before recording a review.")
        if body.status == "changes_requested" and not (body.notes or "").strip():
            raise HTTPException(status_code=400, detail="Add a note before requesting changes.")
        reviewer = body.reviewer_name.strip()
        if not reviewer:
            raise HTTPException(status_code=400, detail="Enter the reviewer name.")

        stmt = select(ReviewRecord).where(ReviewRecord.media_id == media_id, ReviewRecord.project_id == project_id)
        review = (await db.scalars(stmt)).first()
        if review is None:
            review = ReviewRecord(project_id=project_id, media_id=media_id)
            db.add(review)
        review.status = body.status
        review.notes = (body.notes or "").strip() or None
        review.reviewer_name = reviewer
        decision = AnnotationReviewDecision(
            project_id=project_id, media_id=media_id, status=review.status, notes=review.notes,
            reviewer_name=reviewer, annotation_revision=revision,
        )
        db.add(decision)
        await db.flush()
        result = _review_response(media, review, decision)
        await db.commit()
        return result
    except Exception:
        await db.rollback()
        raise


@router.get("/projects/{project_id}/media/{media_id}/review", response_model=ReviewResponse)
async def get_media_review(project_id: str, media_id: str, db: AsyncSession = Depends(get_db)):
    media = await db.get(MediaAsset, media_id)
    if not media or media.project_id != project_id:
        raise HTTPException(status_code=404, detail="Media asset not found")
    stmt = select(ReviewRecord).where(ReviewRecord.media_id == media_id, ReviewRecord.project_id == project_id)
    review = (await db.scalars(stmt)).first()
    decision = await db.scalar(
        select(AnnotationReviewDecision)
        .where(AnnotationReviewDecision.media_id == media_id, AnnotationReviewDecision.project_id == project_id)
        .order_by(AnnotationReviewDecision.created_at.desc(), AnnotationReviewDecision.id.desc()).limit(1)
    )
    return _review_response(media, review, decision)


@router.get("/projects/{project_id}/media/{media_id}/review/history", response_model=List[ReviewDecisionResponse])
async def get_media_review_history(project_id: str, media_id: str, db: AsyncSession = Depends(get_db)):
    media = await db.get(MediaAsset, media_id)
    if not media or media.project_id != project_id:
        raise HTTPException(status_code=404, detail="Media asset not found")
    return (await db.scalars(
        select(AnnotationReviewDecision)
        .where(AnnotationReviewDecision.project_id == project_id, AnnotationReviewDecision.media_id == media_id)
        .order_by(AnnotationReviewDecision.created_at.desc(), AnnotationReviewDecision.id.desc())
    )).all()


@router.get("/projects/{project_id}/review-queue")
async def get_project_review_queue(project_id: str, db: AsyncSession = Depends(get_db)):
    stmt = (
        select(MediaAsset, ReviewRecord)
        .outerjoin(ReviewRecord, (MediaAsset.id == ReviewRecord.media_id) & (ReviewRecord.project_id == project_id))
        .where(MediaAsset.project_id == project_id)
        .order_by(MediaAsset.created_at)
    )
    latest = await latest_review_decisions(project_id, db)
    items = []
    for media, record in (await db.execute(stmt)).all():
        review = _review_response(media, record, latest.get(media.id))
        items.append({
            "media_id": media.id,
            "filename": media.filename,
            "annotation_status": media.annotation_status,
            "review_status": review.status,
            "review_notes": review.notes,
            "reviewer_name": review.reviewer_name,
        })
    return items


@router.post("/projects/{project_id}/review-assignments", response_model=ReviewAssignmentResponse)
async def create_review_assignment(project_id: str, body: ReviewAssignmentCreate, db: AsyncSession = Depends(get_db)):
    media = await lock_annotation_image(body.media_id, db)
    if media is None or media.project_id != project_id:
        raise HTTPException(404, "Media asset not found in this project.")
    reviewer = body.reviewer_name.strip()
    existing = await db.scalar(
        select(AnnotationReviewAssignment).where(
            AnnotationReviewAssignment.project_id == project_id,
            AnnotationReviewAssignment.media_id == body.media_id,
            AnnotationReviewAssignment.reviewer_name == reviewer,
        )
    )
    if existing is not None:
        raise HTTPException(409, "This reviewer already has an assignment for the image.")
    assignment = AnnotationReviewAssignment(
        project_id=project_id,
        media_id=body.media_id,
        reviewer_name=reviewer,
        base_revision=annotation_revision(media.annotations),
    )
    db.add(assignment)
    await db.commit()
    await db.refresh(assignment)
    return assignment


@router.post(
    "/projects/{project_id}/review-assignments/{assignment_id}/submissions",
    response_model=ReviewSubmissionResponse,
)
async def submit_review_assignment(
    project_id: str,
    assignment_id: str,
    body: ReviewSubmissionCreate,
    db: AsyncSession = Depends(get_db),
):
    assignment = await db.get(AnnotationReviewAssignment, assignment_id)
    if assignment is None or assignment.project_id != project_id:
        raise HTTPException(404, "Review assignment not found.")
    if assignment.status == "submitted":
        raise HTTPException(409, "This independent assignment already has a submission.")
    if body.annotation_revision != assignment.base_revision:
        raise HTTPException(409, "Submit against the assignment revision only.")
    submission = AnnotationReviewSubmission(
        assignment_id=assignment.id,
        project_id=project_id,
        media_id=assignment.media_id,
        reviewer_name=assignment.reviewer_name,
        annotation_revision=body.annotation_revision,
        annotations=body.annotations,
    )
    assignment.status = "submitted"
    db.add(submission)
    await db.commit()
    await db.refresh(submission)
    return submission


@router.get("/projects/{project_id}/review-submissions")
async def list_review_submissions(project_id: str, db: AsyncSession = Depends(get_db)):
    if await db.scalar(select(Project.id).where(Project.id == project_id)) is None:
        raise HTTPException(404, "Project not found.")
    submissions = (await db.scalars(
        select(AnnotationReviewSubmission)
        .where(AnnotationReviewSubmission.project_id == project_id)
        .order_by(AnnotationReviewSubmission.created_at.desc(), AnnotationReviewSubmission.id.desc())
    )).all()
    return [
        ReviewSubmissionResponse.model_validate(submission).model_dump()
        for submission in submissions
    ]


@router.post("/projects/{project_id}/media/{media_id}/adjudicate")
async def adjudicate_review(
    project_id: str,
    media_id: str,
    body: ReviewAdjudicationCreate,
    db: AsyncSession = Depends(get_db),
):
    media = await lock_annotation_image(media_id, db)
    if media is None or media.project_id != project_id:
        raise HTTPException(404, "Media asset not found.")
    submission = await db.get(AnnotationReviewSubmission, body.chosen_submission_id)
    if submission is None or submission.project_id != project_id or submission.media_id != media_id:
        raise HTTPException(404, "Chosen review submission not found for this image.")
    if submission.annotation_revision != body.annotation_revision:
        raise HTTPException(409, "The adjudication revision does not match the chosen submission.")

    classes = set((await db.scalars(
        select(ProjectClass.id).where(ProjectClass.project_id == project_id)
    )).all())
    await db.execute(delete(Annotation).where(Annotation.media_id == media_id))
    for item in submission.annotations:
        class_id = item.get("project_class_id")
        annotation_type = item.get("annotation_type", "box")
        coordinates = item.get("coordinates")
        bbox = item.get("bbox")
        if class_id not in classes or not isinstance(coordinates, dict) or not isinstance(bbox, dict):
            raise HTTPException(422, "The chosen submission contains invalid geometry or labels.")
        incoming = AnnotationCreate(
            project_class_id=class_id,
            annotation_type=annotation_type,
            coordinates=coordinates,
            bbox=bbox,
            area=item.get("area"),
        )
        geometry = validated_annotation(incoming, media.width, media.height)
        db.add(Annotation(media_id=media_id, project_class_id=class_id, annotation_type=annotation_type,
                         coordinates=geometry["coordinates"], bbox=geometry["bbox"], area=geometry["area"]))
    await db.flush()
    adjudication = AnnotationAdjudication(
        project_id=project_id,
        media_id=media_id,
        reviewer_name=body.reviewer_name,
        chosen_submission_id=submission.id,
        annotation_revision=annotation_revision(await annotation_rows(media_id, db)),
        notes=body.notes,
    )
    db.add(adjudication)
    await db.commit()
    await db.refresh(adjudication)
    return {
        "id": adjudication.id,
        "project_id": adjudication.project_id,
        "media_id": adjudication.media_id,
        "reviewer_name": adjudication.reviewer_name,
        "chosen_submission_id": adjudication.chosen_submission_id,
        "annotation_revision": adjudication.annotation_revision,
        "notes": adjudication.notes,
        "created_at": adjudication.created_at,
    }
