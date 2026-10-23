const API_BASE_URL = 'http://127.0.0.1:8000';

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || `Request failed: ${path}`);
  }
  return res.json();
}

// --- Dataset versions ---
export interface DatasetVersion {
  id: string; project_id: string; version: number;
  description?: string; sha256: string;
  image_count: number; annotation_count: number;
  train_ratio: number; created_at: string;
}
export const fetchDatasetVersions = (pid: string) =>
  req<DatasetVersion[]>(`/projects/${pid}/dataset-versions`);
export const createDatasetVersion = (pid: string, description?: string, train_ratio = 0.8) =>
  req<DatasetVersion>(`/projects/${pid}/dataset-versions`, {
    method: 'POST', body: JSON.stringify({ description, train_ratio }),
  });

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
export const inferStoredMedia = (mediaId: string, model_version_id?: string) =>
  req<{ detections: Detection[]; latency_ms: number; model_version_id?: string }>(
    `/media/${mediaId}/infer${model_version_id ? `?model_version_id=${model_version_id}` : ''}`,
    { method: 'POST' },
  );
export async function inferUpload(projectId: string, file: File, model_version_id?: string) {
  const fd = new FormData();
  fd.append('file', file);
  const res = await fetch(
    `${API_BASE_URL}/projects/${projectId}/infer/image${model_version_id ? `?model_version_id=${model_version_id}` : ''}`,
    { method: 'POST', body: fd },
  );
  if (!res.ok) throw new Error('Inference failed');
  return res.json();
}
export const sendToLabeling = (mediaId: string, detections: Detection[], confidence = 0.5) =>
  req<any[]>(`/media/${mediaId}/annotations/from-inference`, {
    method: 'POST', body: JSON.stringify({ detections, confidence }),
  });
export const fetchModelUsage = (modelId: string) => req<any>(`/models/${modelId}/usage`);
export const createApiKey = (name: string) => req<any>(`/api-keys`, { method: 'POST', body: JSON.stringify({ name }) });

// --- Export / benchmark ---
export const runExports = (projectId: string, formats: string[], model_version_id?: string) =>
  req<any[]>(`/projects/${projectId}/exports${model_version_id ? `?model_version_id=${model_version_id}` : ''}`, {
    method: 'POST', body: JSON.stringify({ formats }),
  });
export const runBenchmark = (projectId: string, formats: string[], model_version_id?: string) =>
  req<any[]>(`/projects/${projectId}/benchmark`, {
    method: 'POST', body: JSON.stringify({ formats, model_version_id }),
  });
export const fetchBenchmarks = (projectId: string) => req<any[]>(`/projects/${projectId}/benchmarks`);
