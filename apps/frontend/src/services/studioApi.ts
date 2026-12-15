import { apiJson as req } from '@/services/apiClient';

// --- Dataset versions ---
export interface DatasetVersion {
  id: string; project_id: string; version: number;
  description?: string; sha256: string;
  image_count: number; annotation_count: number;
  train_ratio: number; holdout_ratio: number; created_at: string;
}
export const fetchDatasetVersions = (pid: string) =>
  req<DatasetVersion[]>(`/projects/${pid}/dataset-versions`);
export const createDatasetVersion = (pid: string, description?: string, train_ratio = 0.8, holdout_ratio = 0.1) =>
  req<DatasetVersion>(`/projects/${pid}/dataset-versions`, {
    method: 'POST', body: JSON.stringify({ description, train_ratio, holdout_ratio }),
  });

export interface DatasetSlice {
  id: string;
  project_id: string;
  dataset_version_id: string;
  name: string;
  filters: {
    split?: 'train' | 'val' | 'holdout';
    capture_group?: string;
    class_names?: string[];
    object_size?: 'small' | 'medium' | 'large';
  };
  media_ids: string[];
  sha256: string;
  created_at: string;
}

export interface DatasetSliceMembership {
  slice_id: string;
  name: string;
  base_version_id: string;
  base_version: number;
  newest_version_id: string | null;
  newest_version: number | null;
  base_media_ids: string[];
  newest_media_ids: string[];
  added_media_ids: string[];
  removed_media_ids: string[];
}

export const createDatasetSlice = (
  projectId: string,
  versionId: string,
  input: { name: string; split?: string; capture_group?: string; class_names?: string[]; object_size?: string },
) =>
  req<DatasetSlice>(`/projects/${projectId}/dataset-versions/${versionId}/slices`, {
    method: 'POST',
    body: JSON.stringify(input),
  });

export const fetchDatasetSlices = (projectId: string) =>
  req<DatasetSlice[]>(`/projects/${projectId}/dataset-slices`);

export const fetchDatasetSliceMembership = (sliceId: string) =>
  req<DatasetSliceMembership>(`/dataset-slices/${sliceId}/membership`);

// --- Training presets + compare ---
export const fetchTrainingPresets = () => req<{ name: string; config: any; yaml: string }[]>(`/training/presets`);
export interface RunCompare { runs: any[]; param_keys: string[]; metric_keys: string[] }
export const compareRuns = (ids: string[]) =>
  req<RunCompare>(`/training-runs-compare?ids=${ids.join(',')}`);

// --- Model registry ---
export interface ModelVersion {
  id: string; project_id: string; training_run_id: string;
  version: number; stage?: string | null; notes?: string;
  created_at: string; updated_at: string;
}
export const fetchModels = (pid: string) => req<ModelVersion[]>(`/projects/${pid}/models`);
export const registerModel = (pid: string, training_run_id: string, notes?: string) =>
  req<ModelVersion>(`/projects/${pid}/models`, {
    method: 'POST', body: JSON.stringify({ training_run_id, notes }),
  });
export const updateModelStage = (mid: string, stage: string | null) =>
  req<ModelVersion>(`/models/${mid}/stage`, {
    method: 'PATCH', body: JSON.stringify({ stage }),
  });
export interface ReleasePolicy {
  min_map50: number | null;
  min_map50_95: number | null;
  max_latency_ms: number | null;
  max_size_mb: number | null;
}
export const fetchReleasePolicy = (projectId: string) =>
  req<ReleasePolicy>(`/projects/${projectId}/release-policy`);
export const saveReleasePolicy = (projectId: string, policy: ReleasePolicy) =>
  req<ReleasePolicy>(`/projects/${projectId}/release-policy`, {
    method: 'PUT', body: JSON.stringify(policy),
  });
export interface ModelCard {
  model: ModelVersion;
  run_name: string;
  dataset_sha256: string | null;
  checkpoint_sha256: string | null;
  artifact_sha256: string | null;
  evaluation: BenchmarkResult | null;
  rollback_model_id: string | null;
  history: {
    model_id: string; replaced_model_id: string | null; evaluation_id: string | null;
    from_stage: string | null; to_stage: string | null; action: string; created_at: string;
    release_evidence: {
      artifact_sha256: string;
      policy: Partial<ReleasePolicy>;
      checks: Record<string, { limit: number; measured: number | null; passed: boolean }>;
      passed: boolean;
    } | null;
  }[];
}
export const fetchModelCard = (modelId: string) => req<ModelCard>(`/models/${modelId}/card`);
export const rollbackModel = (modelId: string) =>
  req<ModelVersion>(`/models/${modelId}/rollback`, { method: 'POST' });

// --- Auto-label ---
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

// --- Health ---
export interface HealthResponse {
  class_distribution: Record<string, number>; imbalance_ratio: number;
  bbox_stats: any; heatmap: number[][]; flags: any[];
  image_count: number; annotation_count: number;
}
export const fetchHealth = (pid: string) => req<HealthResponse>(`/projects/${pid}/health`);

// --- Inference ---
export interface Detection { bbox: { x: number; y: number; w: number; h: number }; confidence: number; class_id: string; class_name: string }
export interface InferenceResult {
  detections: Detection[];
  latency_ms: number;
  model_version_id?: string | null;
  execution_mode: 'real' | 'demo';
  labeling_receipt?: string | null;
}

function inferenceQuery(modelId?: string, demo = false) {
  const params = new URLSearchParams();
  if (demo) params.set('demo_mode', 'true');
  else if (modelId) params.set('model_version_id', modelId);
  return params.toString();
}

export const inferStoredMedia = (mediaId: string, modelId?: string, demo = false) =>
  req<InferenceResult>(`/media/${mediaId}/infer?${inferenceQuery(modelId, demo)}`, { method: 'POST' });

export async function inferUpload(projectId: string, file: File, modelId?: string, demo = false): Promise<InferenceResult> {
  const body = new FormData();
  body.append('file', file);
  return req<InferenceResult>(`/projects/${projectId}/infer/image?${inferenceQuery(modelId, demo)}`, { method: 'POST', body });
}

export const sendToLabeling = (mediaId: string, detections: Detection[], confidence: number, receipt: string) =>
  req<unknown[]>(`/media/${mediaId}/annotations/from-inference`, {
    method: 'POST', body: JSON.stringify({ detections, confidence, receipt }),
  });
export const fetchModelUsage = (modelId: string) => req<any>(`/models/${modelId}/usage`);
export const createApiKey = (name: string) => req<any>(`/api-keys`, { method: 'POST', body: JSON.stringify({ name }) });

// --- Export / benchmark ---
export const runExports = (projectId: string, formats: string[], model_version_id?: string) =>
  req<any[]>(`/projects/${projectId}/exports${model_version_id ? `?model_version_id=${model_version_id}` : ''}`, {
    method: 'POST', body: JSON.stringify({ formats }),
  });
export interface BenchmarkResult {
  id: string; training_run_id: string | null; model_version_id: string | null;
  format: string; device: string; map50: number; map50_95: number; latency_ms: number; size_mb: number;
  measurement_status: 'measured' | 'unverified'; dataset_sha256: string | null;
  runtime: string | null; validation_images: number | null; evaluation_images?: number | null;
  evaluation_split?: 'val' | 'holdout'; dataset_version_id?: string | null;
}
export const runBenchmark = (projectId: string, runId: string, split: 'val' | 'holdout' = 'val') =>
  req<BenchmarkResult[]>(`/projects/${projectId}/benchmark?training_run_id=${encodeURIComponent(runId)}`, {
    method: 'POST', body: JSON.stringify({
      formats: ['onnx'], ...(split === 'holdout' ? { evaluation_split: split } : {}),
    }),
  });
export const fetchBenchmarks = (projectId: string) => req<BenchmarkResult[]>(`/projects/${projectId}/benchmarks`);

// --- v1.1 Studio Features ---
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

export interface ConfusionMatrixData {
  training_run_id: string; evaluation_split?: 'val' | 'holdout'; dataset_version_id?: string | null;
  dataset_sha256?: string | null; classes: string[]; matrix: number[][]; background_row?: number[]; background_col?: number[];
  curve_classes: string[];
}
export const fetchConfusionMatrix = (runId: string) =>
  req<ConfusionMatrixData>(`/training-runs/${runId}/metrics/confusion-matrix`);
export const fetchPRCurve = (runId: string, className: string) =>
  req<{ class_name: string; auc: number; points: { precision: number; recall: number }[] }>(
    `/training-runs/${runId}/metrics/pr-curves/${encodeURIComponent(className)}`
  );
export interface PredictionErrors {
  confidence_threshold: number; iou_threshold: number; evaluation_split?: 'val' | 'holdout';
  dataset_version_id?: string | null; dataset_sha256?: string | null;
  images: {
    image_id: number; media_id: string | null; filename: string;
    false_positives: Record<string, number>; misses: Record<string, number>;
  }[];
}
export const fetchPredictionErrors = (runId: string) =>
  req<PredictionErrors>(`/training-runs/${runId}/metrics/prediction-errors`);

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

export const inferStoredMediaSliced = (
  mediaId: string, sliceW = 640, sliceH = 640, overlap = 0.2, modelVersionId?: string
) =>
  req<{ detections: Detection[]; latency_ms: number; model_version_id?: string }>(
    `/media/${mediaId}/infer/sliced?slice_width=${sliceW}&slice_height=${sliceH}&overlap_ratio=${overlap}${
      modelVersionId ? `&model_version_id=${modelVersionId}` : ''
    }`,
    { method: 'POST' }
  );

export interface BatchAugmentationReport {
  recipe_id: string; seed: number; total_samples: number; overall_survival_rate: number | null;
  per_class: { class_id: string; name: string; original: number; surviving: number }[];
  samples: {
    media_id: string; filename: string; before_url?: string; after_url?: string; original_boxes: number;
    surviving_boxes?: number; survival_rate?: number | null; error?: string;
  }[];
}

export const batchPreviewAugmentation = (recipeId: string, sampleLimit = 8, seed = 0) =>
  req<BatchAugmentationReport>(`/augmentation-recipes/${recipeId}/batch-preview?sample_limit=${sampleLimit}&seed=${seed}`, { method: 'POST' });

export const fetchReproducibilitySnapshot = (runId: string) =>
  req<{ training_run_id: string; snapshot_data: any; created_at: string }>(`/training-runs/${runId}/snapshot`);

export const reRunFromSnapshot = (runId: string) =>
  req<any>(`/training-runs/${runId}/re-run`, { method: 'POST' });



// --- F3 Semantic Dataset Diff ---
export interface DatasetDiffResponse {
  v1_id: string; v1_version: number; v2_id: string; v2_version: number;
  added_images: string[]; removed_images: string[]; common_images_count: number;
  total_annotations_v1: number; total_annotations_v2: number;
  annotations_delta: number; class_distribution_deltas: Record<string, number>;
  changed_images?: {
    media_id: string; filename: string; available_in_newer_version: boolean; reasons: string[];
    annotations: { id: string; change: 'added' | 'removed' | 'edited'; label: string }[];
  }[];
}
export const diffDatasetVersions = (v1Id: string, v2Id: string) =>
  req<DatasetDiffResponse>(`/dataset-versions/${v1Id}/diff/${v2Id}`);

// --- F7 Model Ensemble ---
export interface EnsembleModel {
  id: string; project_id: string; name: string;
  model_version_ids: string[]; weights: number[];
  iou_threshold: number; created_at: string;
}
export const createEnsemble = (projectId: string, name: string, modelVersionIds: string[], weights?: number[]) =>
  req<EnsembleModel>(`/projects/${projectId}/ensembles`, {
    method: 'POST', body: JSON.stringify({ name, model_version_ids: modelVersionIds, weights }),
  });
export const listEnsembles = (projectId: string) =>
  req<EnsembleModel[]>(`/projects/${projectId}/ensembles`);

// --- F19 Collaborative Review Workflow ---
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

// --- F1 SAM 2 Auto-Seg ---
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

// --- F5 Explainability / Grad-CAM ---
export interface ExplainResponse {
  cam_type: string;
  target_layer: string;
  target_class: string;
  image_width: number;
  image_height: number;
  base64_overlay: string;
  heatmap_url: string;
}
export const explainModelPrediction = (
  modelId: string,
  imageId?: string,
  targetClass?: string,
  layer?: string
) =>
  req<ExplainResponse>(`/models/${modelId}/explain`, {
    method: 'POST',
    body: JSON.stringify({ image_id: imageId, target_class: targetClass, layer }),
  });

// --- F2 Video Propagation ---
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

// --- F14 RTSP / IP Camera Connector ---
export interface CameraModel {
  id: string;
  project_id: string;
  name: string;
  rtsp_url: string;
  has_credentials: boolean;
  last_snapshot_at?: string;
  created_at: string;
}
export const listCameras = (projectId: string) =>
  req<CameraModel[]>(`/projects/${projectId}/cameras`);
export const createCamera = (
  projectId: string,
  data: { name: string; rtsp_url: string; username?: string; password?: string }
) =>
  req<CameraModel>(`/projects/${projectId}/cameras`, {
    method: 'POST',
    body: JSON.stringify(data),
  });
export const grabCameraSnapshot = (cameraId: string) =>
  req<{ camera_id: string; media_id: string; snapshot_path: string; width: number; height: number }>(
    `/cameras/${cameraId}/snapshot`,
    { method: 'POST' }
  );

// --- F9 Edge Deploy Preset Generator ---
export interface EdgePreset {
  preset_id: string;
  target_name: string;
  format: string;
  device: string;
  runtime: string;
  package: string;
}
export interface EdgeExportBundle {
  model_id: string;
  preset_id: string;
  target_name: string;
  format: string;
  readme_md: string;
  infer_script_py: string;
  config: any;
  bundle_status: string;
}
export const fetchEdgePresets = () => req<EdgePreset[]>(`/models/edge-presets`);
export const exportEdgePreset = (modelId: string, targetPreset: string) =>
  req<EdgeExportBundle>(`/models/${modelId}/export/edge`, {
    method: 'POST',
    body: JSON.stringify({ target_preset: targetPreset }),
  });

// --- F4 Hyperparameter Search (Optuna) ---
export interface HPSearchData {
  search_id: string;
  project_id: string;
  status: string;
  completed_trials: number;
  total_trials: number;
  maximize_metric: string;
  best_params?: Record<string, any>;
  best_value?: number;
  trials: { trial_id: number; params: Record<string, any>; value: number; epoch: number }[];
}
export const startHPSearch = (
  projectId: string,
  searchSpace: Record<string, any>,
  nTrials = 10,
  maximizeMetric = 'val/mAP50'
) =>
  req<HPSearchData>(`/projects/${projectId}/hp-searches`, {
    method: 'POST',
    body: JSON.stringify({ search_space: searchSpace, n_trials: nTrials, maximize_metric: maximizeMetric }),
  });
export const fetchHPSearchStatus = (searchId: string) =>
  req<HPSearchData>(`/hp-searches/${searchId}/status`);

// --- F11 Synthetic Data Generation ---
export interface SyntheticBatchResult {
  batch_id: string;
  count: number;
  samples: { filename: string; file_path: string; width: number; height: number; is_synthetic: boolean; annotations: any[] }[];
}
export const generateSyntheticBatch = (projectId: string, count = 5) =>
  req<SyntheticBatchResult>(`/projects/${projectId}/synthetic-batches`, {
    method: 'POST',
    body: JSON.stringify({ count }),
  });

// --- F12 Inter-Annotator Agreement (IAA) ---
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

// --- F13 Model Distillation Pipeline ---
export interface DistillationResult {
  distillation_id: string;
  project_id: string;
  teacher_model_id: string;
  student_variant: string;
  epochs: number;
  temperature: number;
  alpha: number;
  status: string;
}
export const startDistillationRun = (
  projectId: string,
  teacherModelId: string,
  studentVariant = 'yolov8n.pt',
  epochs = 50,
  temperature = 2.5,
  alpha = 0.6
) =>
  req<DistillationResult>(`/projects/${projectId}/distillation-runs`, {
    method: 'POST',
    body: JSON.stringify({
      teacher_model_id: teacherModelId,
      student_variant: studentVariant,
      epochs,
      temperature,
      alpha,
    }),
  });

// --- F18 Model Plugins ---
export interface PluginInfo {
  plugin_name: string;
  plugin_class: string;
  status: string;
}
export const listPlugins = () => req<PluginInfo[]>(`/plugins`);

// --- F20 Local Semantic Search & Clustering ---
export interface SemanticSearchResult {
  query: string;
  total_results: number;
  results: { id: string; filename: string; similarity_score: number }[];
}
export const searchSemanticImages = (projectId: string, query: string, topK = 6) =>
  req<SemanticSearchResult>(`/projects/${projectId}/search`, {
    method: 'POST',
    body: JSON.stringify({ query, top_k: topK }),
  });

export interface ClusterListResult {
  project_id: string;
  clusters: { cluster_id: number; size: number; member_ids: string[] }[];
}
export const listImageClusters = (projectId: string, numClusters = 3) =>
  req<ClusterListResult>(`/projects/${projectId}/clusters?num_clusters=${numClusters}`);


