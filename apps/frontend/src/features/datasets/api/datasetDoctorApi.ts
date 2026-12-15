import { apiJson } from '@/services/apiClient';

export interface DoctorImage {
  id: string;
  filename: string;
  capture_group: string | null;
  split: 'train' | 'val' | 'holdout' | null;
}

export interface DoctorPair {
  a: string;
  b: string;
  reasons: ('visual' | 'group' | 'exact')[];
  distance: number | null;
  leakage: boolean;
}

export interface DoctorReport {
  images: DoctorImage[];
  class_counts: { label: string; count: number }[];
  missing: string[];
  missing_count: number;
  pairs: DoctorPair[];
  pair_count: number;
  leakage_count: number;
  image_count: number;
  scanned: number;
  version: { id: string; number: number; sha256: string; train_ratio: number; holdout_ratio: number } | null;
  scan?: { id: string; cursor: number; status: 'running' | 'completed'; image_count: number };
}

const doctorPath = (projectId: string) => `/projects/${encodeURIComponent(projectId)}/dataset-doctor`;
export const fetchDatasetDoctor = (projectId: string, signal?: AbortSignal) =>
  apiJson<DoctorReport>(doctorPath(projectId), { signal });

export const mergeCaptureGroups = (projectId: string, first: DoctorImage, second: DoctorImage) =>
  apiJson<{ capture_group: string; image_count: number }>(`${doctorPath(projectId)}/group`, {
    method: 'POST',
    body: JSON.stringify({ a: first.id, b: second.id, group_a: first.capture_group, group_b: second.capture_group }),
  });

export const fetchFrozenManifest = (id: string) =>
  apiJson<unknown>(`/dataset-versions/${encodeURIComponent(id)}/manifest`);

export const resetDatasetDoctorScan = (projectId: string) =>
  apiJson<DoctorReport>(`${doctorPath(projectId)}/scan/reset`, { method: 'POST' });

export const advanceDatasetDoctorScan = (projectId: string) =>
  apiJson<DoctorReport>(`${doctorPath(projectId)}/scan/step`, { method: 'POST' });
