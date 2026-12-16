import { apiJson as req } from '@/services/apiClient';
import { type BenchmarkResult } from '@/features/mlops/api/modelEvaluationApi';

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

export interface ReleasePolicy {
  min_map50: number | null;
  min_map50_95: number | null;
  max_latency_ms: number | null;
  max_size_mb: number | null;
}

export const fetchReleasePolicy = (projectId: string) =>
  req<ReleasePolicy>(`/projects/${projectId}/release-policy`);

export const saveReleasePolicy = (projectId: string, policy: ReleasePolicy) =>
  req<ReleasePolicy>(`/projects/${projectId}/release-policy`, {
    method: 'PUT', body: JSON.stringify(policy),
  });

export interface ModelCard {
  model: ModelVersion;
  run_name: string;
  dataset_sha256: string | null;
  checkpoint_sha256: string | null;
  artifact_sha256: string | null;
  evaluation: BenchmarkResult | null;
  rollback_model_id: string | null;
  history: {
    model_id: string; replaced_model_id: string | null; evaluation_id: string | null;
    from_stage: string | null; to_stage: string | null; action: string; created_at: string;
    release_evidence: {
      artifact_sha256: string;
      policy: Partial<ReleasePolicy>;
      checks: Record<string, { limit: number; measured: number | null; passed: boolean }>;
      passed: boolean;
    } | null;
  }[];
}

export const fetchModelCard = (modelId: string) => req<ModelCard>(`/models/${modelId}/card`);

export const rollbackModel = (modelId: string) =>
  req<ModelVersion>(`/models/${modelId}/rollback`, { method: 'POST' });

export interface EnsembleModel {
  id: string; project_id: string; name: string;
  model_version_ids: string[]; weights: number[];
  iou_threshold: number; created_at: string;
}

export const createEnsemble = (projectId: string, name: string, modelVersionIds: string[], weights?: number[]) =>
  req<EnsembleModel>(`/projects/${projectId}/ensembles`, {
    method: 'POST', body: JSON.stringify({ name, model_version_ids: modelVersionIds, weights }),
  });

export const listEnsembles = (projectId: string) =>
  req<EnsembleModel[]>(`/projects/${projectId}/ensembles`);

export interface DistillationResult {
  distillation_id: string;
  project_id: string;
  teacher_model_id: string;
  student_variant: string;
  epochs: number;
  temperature: number;
  alpha: number;
  status: string;
}

export const startDistillationRun = (
  projectId: string,
  teacherModelId: string,
  studentVariant = 'yolov8n.pt',
  epochs = 50,
  temperature = 2.5,
  alpha = 0.6
) =>
  req<DistillationResult>(`/projects/${projectId}/distillation-runs`, {
    method: 'POST',
    body: JSON.stringify({
      teacher_model_id: teacherModelId,
      student_variant: studentVariant,
      epochs,
      temperature,
      alpha,
    }),
  });
