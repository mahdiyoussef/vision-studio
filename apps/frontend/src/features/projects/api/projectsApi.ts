import { Project, ProjectCreate, ProjectUpdate } from '@vision-studio/shared-types';

import { apiFetch, apiJson } from '@/services/apiClient';

export async function fetchProjects(): Promise<Project[]> {
  return apiJson('/projects');
}

export async function createProject(data: ProjectCreate): Promise<Project> {
  return apiJson('/projects', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
}

export async function getProject(id: string): Promise<Project> {
  return apiJson(`/projects/${id}`);
}

export async function updateProject(id: string, data: ProjectUpdate): Promise<Project> {
  return apiJson(`/projects/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
}

export async function deleteProject(id: string): Promise<void> {
  await apiFetch(`/projects/${id}`, {
    method: 'DELETE',
  });
}

export interface ClassRetirementPlan {
  source_id: string;
  source_name: string;
  destination_id: string | null;
  destination_name: string | null;
  annotation_count: number;
  image_count: number;
  revision: string;
}

async function classRequest<T>(
  projectId: string, classId: string, action: string, method: 'POST' | 'PATCH', body: object,
): Promise<T> {
  const path = `/projects/${encodeURIComponent(projectId)}/classes/${encodeURIComponent(classId)}${action}`;
  return apiJson(path, {
    method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
}

export function renameProjectClass(projectId: string, classId: string, name: string) {
  return classRequest<import('@vision-studio/shared-types').ProjectClass>(projectId, classId, '', 'PATCH', { name });
}

export function previewClassRetirement(projectId: string, classId: string, destinationId: string | null) {
  return classRequest<ClassRetirementPlan>(projectId, classId, '/retirement-preview', 'POST', { destination_id: destinationId });
}

export function retireProjectClass(projectId: string, plan: ClassRetirementPlan) {
  return classRequest<ClassRetirementPlan>(projectId, plan.source_id, '/retire', 'POST', {
    destination_id: plan.destination_id, revision: plan.revision,
  });
}
