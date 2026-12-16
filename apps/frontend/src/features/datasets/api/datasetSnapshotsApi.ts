import { apiJson as req } from '@/services/apiClient';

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

export interface HealthResponse {
  class_distribution: Record<string, number>; imbalance_ratio: number;
  bbox_stats: any; heatmap: number[][]; flags: any[];
  image_count: number; annotation_count: number;
}

export const fetchHealth = (pid: string) => req<HealthResponse>(`/projects/${pid}/health`);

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
