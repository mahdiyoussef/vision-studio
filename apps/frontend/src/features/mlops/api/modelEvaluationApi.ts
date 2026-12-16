import { apiJson as req } from '@/services/apiClient';

export interface RunCompare { runs: any[]; param_keys: string[]; metric_keys: string[] }

export const compareRuns = (ids: string[]) =>
  req<RunCompare>(`/training-runs-compare?ids=${ids.join(',')}`);

export const fetchModelUsage = (modelId: string) => req<any>(`/models/${modelId}/usage`);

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
