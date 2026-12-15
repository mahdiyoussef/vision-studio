import { MediaAsset, Annotation, BulkUploadReport } from '@vision-studio/shared-types';

import { API_BASE_URL } from '@/services/runtimeOrigin';
import { ApiError, apiFetch, apiJson, readApiJson } from '@/services/apiClient';

export async function uploadProjectMedia(projectId: string, files: FileList | File[]): Promise<BulkUploadReport> {
  const formData = new FormData();
  Array.from(files).forEach((file) => {
    formData.append('files', file);
  });

  return apiJson(`/projects/${encodeURIComponent(projectId)}/media`, {
    method: 'POST',
    body: formData,
  });

}

export async function fetchProjectMedia(projectId: string): Promise<MediaAsset[]> {
  return apiJson(`/projects/${encodeURIComponent(projectId)}/media`);
}

export function getMediaFileUrl(mediaId: string): string {
  return `${API_BASE_URL}/media/${encodeURIComponent(mediaId)}/file`;
}

export function getMediaThumbnailUrl(mediaId: string): string {
  return `${API_BASE_URL}/media/${encodeURIComponent(mediaId)}/thumbnail`;
}

export interface AnnotationSnapshot {
  annotations: Annotation[];
  revision: string;
}

export type AnnotationInput = Omit<Annotation, 'id' | 'media_id' | 'created_at' | 'updated_at'> & { id?: string };

export class AnnotationConflictError extends ApiError {
  constructor(message: string, requestId?: string) {
    super(message, 'stale_revision', 412, requestId);
    this.name = 'AnnotationConflictError';
  }
}

async function readSnapshot(response: Response): Promise<AnnotationSnapshot> {
  const revision = response.headers.get('ETag');
  if (!revision) throw new ApiError('The annotation server omitted its revision. Reload the image before editing.', 'invalid_response');
  return { annotations: await readApiJson(response), revision };
}

export async function fetchMediaAnnotations(mediaId: string): Promise<AnnotationSnapshot> {
  const response = await apiFetch(`/media/${encodeURIComponent(mediaId)}/annotations`);
  return readSnapshot(response);
}

export async function downloadLabelMeAnnotations(mediaId: string, filename: string): Promise<void> {
  const response = await apiFetch(`/media/${encodeURIComponent(mediaId)}/annotations/labelme`);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = `${filename.replace(/\.[^.]+$/, '')}.json`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

export async function saveMediaAnnotations(mediaId: string, annotations: AnnotationInput[], revision: string): Promise<AnnotationSnapshot> {
  try {
    const response = await apiFetch(`/media/${encodeURIComponent(mediaId)}/annotations`, {
      method: 'POST',
      headers: { 'If-Match': revision },
      body: JSON.stringify(annotations),
    });
    return readSnapshot(response);
  } catch (error) {
    if (error instanceof ApiError && error.status === 412) throw new AnnotationConflictError(error.message, error.requestId);
    throw error;
  }
}

export async function exportDataset(projectId: string, format: 'coco' | 'yolo', trainRatio = 0.8): Promise<Blob | any> {
  const response = await apiFetch(`/projects/${encodeURIComponent(projectId)}/export`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ format, train_ratio: trainRatio }),
  });

  if (format === 'yolo') {
    return response.blob();
  }
  return readApiJson(response);
}

export async function saveCaptureGroup(mediaId: string, group: string): Promise<MediaAsset> {
  return apiJson(`/media/${encodeURIComponent(mediaId)}/capture-group`, {
    method: 'PATCH', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ capture_group: group }),
  });
}
