const API_BASE_URL = 'http://127.0.0.1:8000';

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

export interface PreviewResponse {
  transformed_image_base64: string;
  original_image_base64?: string;
  transformed_annotations: {
    annotation_type: string;
    bbox: { x: number; y: number; w: number; h: number };
    coordinates: any;
  }[];
}

export async function createAugmentationRecipe(
  projectId: string,
  name: string,
  pipelineSpec: TransformStep[]
): Promise<AugmentationRecipe> {
  const response = await fetch(`${API_BASE_URL}/projects/${projectId}/augmentation-recipes`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name, pipeline_spec: pipelineSpec }),
  });

  if (!response.ok) {
    const err = await response.json().catch(() => ({ detail: 'Failed to save recipe' }));
    throw new Error(err.detail || 'Failed to save recipe');
  }

  return response.json();
}

export async function fetchAugmentationRecipes(projectId: string): Promise<AugmentationRecipe[]> {
  const response = await fetch(`${API_BASE_URL}/projects/${projectId}/augmentation-recipes`);
  if (!response.ok) {
    throw new Error('Failed to fetch recipes');
  }
  return response.json();
}

export async function previewAugmentation(
  pipelineSpec: TransformStep[],
  sampleBbox?: { x: number; y: number; w: number; h: number },
  mediaId?: string
): Promise<PreviewResponse> {
  const response = await fetch(`${API_BASE_URL}/augmentation-recipes/preview`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ pipeline_spec: pipelineSpec, sample_bbox: sampleBbox, media_id: mediaId }),
  });

  if (!response.ok) {
    const err = await response.json().catch(() => ({ detail: 'Preview failed' }));
    throw new Error(err.detail || 'Preview failed');
  }

  return response.json();
}
