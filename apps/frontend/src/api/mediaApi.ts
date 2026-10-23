import { MediaAsset, Annotation, BulkUploadReport } from '@vision-studio/shared-types';

const API_BASE_URL = 'http://127.0.0.1:8000';

export async function uploadProjectMedia(projectId: string, files: FileList | File[]): Promise<BulkUploadReport> {
  const formData = new FormData();
  Array.from(files).forEach((file) => {
    formData.append('files', file);
  });

  const response = await fetch(`${API_BASE_URL}/projects/${projectId}/media`, {
    method: 'POST',
    body: formData,
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: 'Failed to upload media' }));
    throw new Error(error.detail || 'Failed to upload media');
  }

  return response.json();
}

export async function fetchProjectMedia(projectId: string): Promise<MediaAsset[]> {
  const response = await fetch(`${API_BASE_URL}/projects/${projectId}/media`);
  if (!response.ok) {
    throw new Error('Failed to fetch media assets');
  }
  return response.json();
}

export function getMediaFileUrl(mediaId: string): string {
  return `${API_BASE_URL}/media/${mediaId}/file`;
}

export function getMediaThumbnailUrl(mediaId: string): string {
  return `${API_BASE_URL}/media/${mediaId}/thumbnail`;
}

export async function fetchMediaAnnotations(mediaId: string): Promise<Annotation[]> {
  const response = await fetch(`${API_BASE_URL}/media/${mediaId}/annotations`);
  if (!response.ok) {
    throw new Error('Failed to fetch annotations');
  }
  return response.json();
}

export async function saveMediaAnnotations(mediaId: string, annotations: Omit<Annotation, 'id' | 'media_id' | 'created_at' | 'updated_at'>[]): Promise<Annotation[]> {
  const response = await fetch(`${API_BASE_URL}/media/${mediaId}/annotations`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(annotations),
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: 'Failed to save annotations' }));
    throw new Error(error.detail || 'Failed to save annotations');
  }

  return response.json();
}

export async function exportDataset(projectId: string, format: 'coco' | 'yolo', trainRatio = 0.8): Promise<Blob | any> {
  const response = await fetch(`${API_BASE_URL}/projects/${projectId}/export`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ format, train_ratio: trainRatio }),
  });

  if (!response.ok) {
    throw new Error('Dataset export failed');
  }

  if (format === 'yolo') {
    return response.blob();
  }
  return response.json();
}
