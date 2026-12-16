import { apiJson as req } from '@/services/apiClient';

export const autoLabelPreview = (mediaId: string, confidence = 0.35, target_class_id?: string) =>
  req<any[]>(`/media/${mediaId}/auto-label`, {
    method: 'POST', body: JSON.stringify({ confidence, target_class_id }),
  });

export const autoLabelApply = (mediaId: string, confidence = 0.35, target_class_id?: string) =>
  req<any[]>(`/media/${mediaId}/auto-label/apply`, {
    method: 'POST', body: JSON.stringify({ confidence, target_class_id }),
  });

export const smartMask = (media_id: string, click_x: number, click_y: number, target_class_id: string) =>
  req<any>(`/media/smart-mask`, {
    method: 'POST', body: JSON.stringify({ media_id, click_x, click_y, target_class_id }),
  });

export interface LintFlag {
  id: string; media_id: string; annotation_id: string; rule: string;
  severity: string; message: string; dismissed: boolean; created_at: string; rule_version?: number; dismissal_reason?: string;
}

export interface LintReport {
  project_id: string; total_annotations_scanned: number; total_flags: number; flags: LintFlag[];
  dismissed_count?: number;
  similar_images?: { first_media_id: string; first_filename: string; second_media_id: string; second_filename: string; distance: number }[];
}

export const runLinter = (projectId: string) => req<LintReport>(`/projects/${projectId}/lint`, { method: 'POST' });

export const dismissLintFlag = (projectId: string, flagId: string, reason: string) =>
  req<LintFlag>(`/projects/${projectId}/lint/${flagId}/dismiss`, { method: 'PATCH', body: JSON.stringify({ reason }) });

export async function importExternalAnnotations(projectId: string, mediaId: string, file: File) {
  const fd = new FormData();
  fd.append('file', file);
  return req<{ imported_annotations: number; new_classes_created: string[] }>(
    `/projects/${projectId}/media/${mediaId}/import-annotations`, { method: 'POST', body: fd },
  );
}

export interface AnnotationImportCategory {
  name: string;
  class_id: string | null;
  count: number;
}

export interface AnnotationImportShape {
  index: number;
  class_name: string;
  class_id: string | null;
  annotation_type: string;
  bbox: { x: number; y: number; w: number; h: number };
  area: number;
  status: 'mapped' | 'new_label';
}

export interface AnnotationImportPreview {
  format: string;
  media_id: string;
  categories: AnnotationImportCategory[];
  shapes: AnnotationImportShape[];
  losses: { index: number; reason: string }[];
  ready: number;
  revision: string;
}

export async function previewExternalAnnotations(projectId: string, mediaId: string, file: File) {
  const fd = new FormData();
  fd.append('file', file);
  return req<AnnotationImportPreview>(
    `/projects/${projectId}/media/${mediaId}/import-annotations/preview`,
    { method: 'POST', body: fd },
  );
}

export async function applyExternalAnnotations(
  projectId: string,
  mediaId: string,
  file: File,
  mapping: Record<string, string | null>,
  revision: string,
) {
  const fd = new FormData();
  fd.append('file', file);
  fd.append('mapping', JSON.stringify(mapping));
  fd.append('revision', revision);
  return req<{ status: string; imported_annotations: number; new_classes_created: string[] }>(
    `/projects/${projectId}/media/${mediaId}/import-annotations`,
    { method: 'POST', body: fd },
  );
}

export interface SamPredictResponse {
  polygons: [number, number][][];
  scores: number[];
  mask_rle?: string;
  area: number;
  bbox: { x: number; y: number; w: number; h: number };
  adapter: 'sam' | 'sam2' | 'grabcut-fallback';
  model_id: string;
  checkpoint_sha256?: string;
  prompt: {
    positive_points: number;
    negative_points: number;
    box_hint: boolean;
    tolerance: number;
  };
}

export const predictSam = (
  mediaId: string,
  points: [number, number][],
  labels: number[],
  boxHint?: [number, number, number, number],
  tolerance = 1.5
) =>
  req<SamPredictResponse>(`/media/${mediaId}/sam/predict`, {
    method: 'POST',
    body: JSON.stringify({ points, labels, box_hint: boxHint, tolerance }),
  });

export interface VideoPropagateResponse {
  task_id: string;
  propagated_count: number;
  annotations: any[];
}

export const propagateVideoAnnotations = (
  mediaId: string,
  startFrame: number,
  endFrame: number,
  annotationIds: string[] = [],
  tracker = 'csrt'
) =>
  req<VideoPropagateResponse>(`/media/video/${mediaId}/propagate`, {
    method: 'POST',
    body: JSON.stringify({
      start_frame: startFrame,
      end_frame: endFrame,
      annotation_ids: annotationIds,
      tracker,
    }),
  });

export interface IAAReportResult {
  project_id: string;
  cohens_kappa: number;
  mean_box_iou: number;
  match_rate: number;
  total_comparisons: number;
  most_contested: { sample_id: string; agreement_score: number; reason: string }[];
}

export const fetchIAAReport = (
  projectId: string,
  annotatorA = 'annotator_1',
  annotatorB = 'annotator_2',
  iouThreshold = 0.5
) =>
  req<IAAReportResult>(`/projects/${projectId}/iaa-report`, {
    method: 'POST',
    body: JSON.stringify({ annotator_a: annotatorA, annotator_b: annotatorB, iou_threshold: iouThreshold }),
  });
