export type TaskType = 'detection' | 'segmentation' | 'classification' | 'pose' | 'obb';
export type ProjectRecipeId = 'inspection' | 'detection' | 'segmentation' | 'aerial' | 'medical';

export interface HealthResponse {
  status: string;
  version: string;
  timestamp: string;
}

export interface User {
  id: string;
  email: string;
  name: string;
  avatar_url?: string;
  created_at: string;
}

export interface ProjectClass {
  id: string;
  project_id: string;
  name: string;
  color: string;
}

export interface ProjectClassCreate {
  name: string;
  color?: string;
}

export interface Project {
  id: string;
  user_id: string;
  name: string;
  task_type: 'detection' | 'segmentation' | 'classification' | 'pose' | 'obb';
  recipe_id?: ProjectRecipeId | null;
  description?: string;
  classes: ProjectClass[];
  media_count: number;
  created_at: string;
  updated_at: string;
}

export interface ProjectCreate {
  name: string;
  task_type: string;
  recipe_id?: ProjectRecipeId;
  description?: string;
  classes: ProjectClassCreate[];
}

export interface ProjectUpdate {
  name?: string;
  description?: string;
  classes?: ProjectClassCreate[];
  force?: boolean;
}

export type AnnotationShape = 'box' | 'polygon' | 'point' | 'line' | 'polyline' | 'circle';

export interface Annotation {
  id: string;
  media_id: string;
  project_class_id: string;
  annotation_type: AnnotationShape;
  coordinates: any; // {"x": number, "y": number, "w": number, "h": number} or {"points": [[x,y], ...]}
  bbox: { x: number; y: number; w: number; h: number };
  area: number;
  is_model_generated: boolean;
  created_at?: string;
  updated_at?: string;
}

export interface MediaAsset {
  id: string;
  project_id: string;
  filename: string;
  file_path: string;
  thumbnail_path?: string;
  mime_type: string;
  width?: number;
  height?: number;
  capture_group?: string | null;
  annotation_status: 'unannotated' | 'in_progress' | 'completed';
  annotations_count?: number;
  created_at: string;
}

export interface BulkUploadReport {
  uploaded_count: number;
  skipped_count: number;
  skipped_files: { filename: string; reason: string }[];
  media_assets: MediaAsset[];
}

export interface DatasetVersion {
  id: string;
  project_id: string;
  version: number;
  description?: string;
  sha256: string;
  image_count: number;
  annotation_count: number;
  train_ratio: number;
  created_at: string;
}

export interface ModelVersion {
  id: string;
  project_id: string;
  training_run_id: string;
  version: number;
  stage?: string | null;
  notes?: string;
  created_at: string;
  updated_at: string;
}

export interface TrainingRun {
  id: string;
  project_id: string;
  augmentation_recipe_id?: string;
  dataset_version_id?: string;
  name: string;
  model_variant: string;
  status: 'queued' | 'running' | 'completed' | 'failed' | 'cancelled';
  config_yaml: string;
  attempt?: number;
  execution_mode: 'real' | 'demo' | 'unknown';
  metrics_history: any[];
  checkpoint_path?: string;
  error_message?: string;
  device?: string;
  created_at: string;
  updated_at: string;
}

// v1.1 Feature Types
export interface LintFlag {
  id: string;
  media_id: string;
  annotation_id: string;
  rule: 'TRUNCATED_BOX' | 'DUPLICATE_BOX' | 'TINY_BOX' | 'ASPECT_RATIO_OUTLIER' | 'EMPTY_COORDINATES' | 'INVALID_POLYGON';
  severity: 'warning' | 'error' | 'info';
  message: string;
  dismissed: boolean;
}

export interface LintReport {
  project_id: string;
  total_annotations_scanned: number;
  total_flags: number;
  flags: LintFlag[];
}

export interface ConfusionMatrixData {
  training_run_id: string;
  classes: string[];
  matrix: number[][]; // [true_idx][pred_idx]
  background_row?: number[];
  background_col?: number[];
}

export interface PRCurvePoint {
  precision: number;
  recall: number;
}

export interface PRCurveData {
  training_run_id: string;
  class_name: string;
  auc: number;
  points: PRCurvePoint[];
}

export interface SahiConfig {
  slice_height?: number;
  slice_width?: number;
  overlap_height_ratio?: number;
  overlap_width_ratio?: number;
  iou_threshold?: number;
}

export interface BatchAugmentationPreviewSample {
  image_id: string;
  filename: string;
  before_url: string;
  after_url: string;
  original_boxes: number;
  surviving_boxes: number;
  survival_rate: number;
}

export interface BatchAugmentationPreviewReport {
  recipe_id: string;
  total_samples: number;
  overall_survival_rate: number;
  samples: BatchAugmentationPreviewSample[];
}

export interface ReproducibilitySnapshot {
  training_run_id: string;
  dataset_version_sha?: string;
  recipe_id?: string;
  model_variant: string;
  config_yaml: string;
  git_commit?: string;
  python_version: string;
  installed_packages: Record<string, string>;
  captured_at: string;
}

