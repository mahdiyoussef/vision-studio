import { apiJson as req } from '@/services/apiClient';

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

export const createApiKey = (name: string) => req<any>(`/api-keys`, { method: 'POST', body: JSON.stringify({ name }) });

export const inferStoredMediaSliced = (
  mediaId: string, sliceW = 640, sliceH = 640, overlap = 0.2, modelVersionId?: string
) =>
  req<{ detections: Detection[]; latency_ms: number; model_version_id?: string }>(
    `/media/${mediaId}/infer/sliced?slice_width=${sliceW}&slice_height=${sliceH}&overlap_ratio=${overlap}${
      modelVersionId ? `&model_version_id=${modelVersionId}` : ''
    }`,
    { method: 'POST' }
  );
