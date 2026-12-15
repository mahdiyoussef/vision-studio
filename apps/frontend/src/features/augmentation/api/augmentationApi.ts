import { apiJson } from '@/services/apiClient';

export interface TransformStep {
  name: string;
  params: Record<string, any>;
}

export interface AugmentationRecipe {
  id: string;
  project_id: string;
  name: string;
  version: number;
  pipeline_spec: TransformStep[];
  created_at: string;
  updated_at: string;
}

interface PreviewAnnotation {
  annotation_type: string;
  bbox: { x: number; y: number; w: number; h: number };
}

export interface PreviewResponse {
  transformed_image_base64: string;
  original_image_base64?: string;
  original_annotations?: PreviewAnnotation[];
  transformed_annotations: PreviewAnnotation[];
}

export async function createAugmentationRecipe(
  projectId: string,
  name: string,
  pipelineSpec: TransformStep[]
): Promise<AugmentationRecipe> {
  return apiJson(`/projects/${projectId}/augmentation-recipes`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name, pipeline_spec: pipelineSpec }),
  });
}

export async function fetchAugmentationRecipes(projectId: string): Promise<AugmentationRecipe[]> {
  return apiJson(`/projects/${projectId}/augmentation-recipes`);
}

export async function previewAugmentation(
  pipelineSpec: TransformStep[],
  sampleBbox?: { x: number; y: number; w: number; h: number },
  mediaId?: string,
  signal?: AbortSignal,
): Promise<PreviewResponse> {
  return apiJson('/augmentation-recipes/preview', {
    method: 'POST',
    signal,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ pipeline_spec: pipelineSpec, sample_bbox: sampleBbox, media_id: mediaId }),
  });
}
