import { apiJson as req } from '@/services/apiClient';

export type ReviewStatus = 'pending' | 'approved' | 'changes_requested';

export interface ReviewData {
  id: string; project_id: string; media_id: string;
  status: ReviewStatus; notes?: string; reviewer_name: string; created_at: string; updated_at: string;
}

export interface ReviewDecision {
  id: string; status: ReviewStatus; notes?: string; reviewer_name: string; annotation_revision: string; created_at: string;
}

export interface ReviewQueueItem {
  media_id: string; filename: string; annotation_status: string; review_status: ReviewStatus; review_notes?: string;
}

export const submitMediaReview = (projectId: string, mediaId: string, status: ReviewStatus, notes: string, reviewerName: string, revision: string) =>
  req<ReviewData>(`/projects/${projectId}/media/${mediaId}/review`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'If-Match': revision },
    body: JSON.stringify({ status, notes, reviewer_name: reviewerName }),
  });

export const fetchMediaReview = (projectId: string, mediaId: string) =>
  req<ReviewData>(`/projects/${projectId}/media/${mediaId}/review`);

export const fetchMediaReviewHistory = (projectId: string, mediaId: string) =>
  req<ReviewDecision[]>(`/projects/${projectId}/media/${mediaId}/review/history`);

export const fetchReviewQueue = (projectId: string) =>
  req<ReviewQueueItem[]>(`/projects/${projectId}/review-queue`);

export interface ReviewSubmission {
  id: string;
  assignment_id: string;
  project_id: string;
  media_id: string;
  reviewer_name: string;
  annotation_revision: string;
  annotations: any[];
  created_at: string;
}

export const createReviewAssignment = (projectId: string, mediaId: string, reviewerName: string) =>
  req(`/projects/${projectId}/review-assignments`, {
    method: 'POST',
    body: JSON.stringify({ media_id: mediaId, reviewer_name: reviewerName }),
  });

export const fetchReviewSubmissions = (projectId: string) =>
  req<ReviewSubmission[]>(`/projects/${projectId}/review-submissions`);

export const submitReviewAssignment = (
  projectId: string,
  assignmentId: string,
  annotationRevision: string,
  annotations: any[],
) =>
  req<ReviewSubmission>(`/projects/${projectId}/review-assignments/${assignmentId}/submissions`, {
    method: 'POST',
    body: JSON.stringify({ annotation_revision: annotationRevision, annotations }),
  });

export const adjudicateReviewSubmission = (
  projectId: string,
  mediaId: string,
  reviewerName: string,
  chosenSubmissionId: string,
  annotationRevision: string,
  notes?: string,
) =>
  req(`/projects/${projectId}/media/${mediaId}/adjudicate`, {
    method: 'POST',
    body: JSON.stringify({
      reviewer_name: reviewerName,
      chosen_submission_id: chosenSubmissionId,
      annotation_revision: annotationRevision,
      notes: notes || undefined,
    }),
  });
