import { Project, ProjectCreate, ProjectUpdate } from '@vision-studio/shared-types';

import { apiFetch, readApiJson } from './apiClient';

export async function fetchProjects(): Promise<Project[]> {
  const response = await apiFetch(`/projects`);
  return readApiJson(response);
}

export async function createProject(data: ProjectCreate): Promise<Project> {
  const response = await apiFetch(`/projects`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
  return readApiJson(response);
}

export async function getProject(id: string): Promise<Project> {
  const response = await apiFetch(`/projects/${id}`);
  return readApiJson(response);
}

export async function updateProject(id: string, data: ProjectUpdate): Promise<Project> {
  const response = await apiFetch(`/projects/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
  return readApiJson(response);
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
  const response = await apiFetch(path, {
    method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
  return readApiJson(response);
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
