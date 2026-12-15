import { API_BASE_URL } from '@/services/runtimeOrigin';
import { apiJson } from '@/services/apiClient';
import type { Detection } from '@/services/studioApi';

export interface InferenceJobSummary {
  id: string; source: 'images' | 'video' | 'camera'; name: string; cursor: number; total: number;
  execution_mode: 'real' | 'demo'; model_version_id: string | null; training_run_id: string | null; created_at: string;
}

export interface InferenceJobResult {
  index: number; name: string; media_id?: string; has_frame?: boolean; timestamp_seconds?: number;
  captured_at?: string; error?: string; detections?: Detection[]; latency_ms?: number;
}

export interface InferenceJob extends InferenceJobSummary {
  results: InferenceJobResult[];
}

type ModelInput = { model_version_id?: string; demo_mode: boolean };

function endpoint(projectId: string, suffix: string) {
  return `/projects/${encodeURIComponent(projectId)}/inference-jobs${suffix}`;
}

async function request<T>(projectId: string, suffix = '', body?: object | FormData): Promise<T> {
  const init = body instanceof FormData ? { method: 'POST', body }
    : body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : undefined;
  return apiJson<T>(endpoint(projectId, suffix), init);
}

export const listInferenceJobs = (projectId: string) => request<InferenceJobSummary[]>(projectId);
export const getInferenceJob = (projectId: string, jobId: string) =>
  request<InferenceJob>(projectId, `/${encodeURIComponent(jobId)}`);
export const advanceInferenceJob = (projectId: string, jobId: string, cursor: number) =>
  request<InferenceJob>(projectId, `/${encodeURIComponent(jobId)}/step`, { cursor });
export const inferenceFrameUrl = (projectId: string, jobId: string, index: number) =>
  API_BASE_URL + endpoint(projectId, `/${encodeURIComponent(jobId)}/frames/${index}`);
export const createImageJob = (projectId: string, input: ModelInput & { media_ids: string[] }) =>
  request<InferenceJob>(projectId, '/images', input);
export const createCameraJob = (projectId: string, input: ModelInput & { camera_id: string; frames: number }) =>
  request<InferenceJob>(projectId, '/camera', input);
export function createVideoJob(projectId: string, file: File, seconds: number, input: ModelInput) {
  const body = new FormData();
  body.set('file', file);
  body.set('every_seconds', String(seconds));
  body.set('demo_mode', String(input.demo_mode));
  if (input.model_version_id) body.set('model_version_id', input.model_version_id);
  return request<InferenceJob>(projectId, '/video', body);
}
