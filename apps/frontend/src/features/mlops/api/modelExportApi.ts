import { apiJson as req } from '@/services/apiClient';

export const runExports = (projectId: string, formats: string[], model_version_id?: string) =>
  req<any[]>(`/projects/${projectId}/exports${model_version_id ? `?model_version_id=${model_version_id}` : ''}`, {
    method: 'POST', body: JSON.stringify({ formats }),
  });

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
