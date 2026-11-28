import { apiFetch, readApiJson } from './apiClient';
import { desktopBridge } from './desktopSettings';
import type { AnnotationInput } from './mediaApi';

export interface CvatLink {
  server: string;
  task_id: number;
}

export type CvatCredentials = CvatLink & { token: string };
type Shape = Pick<AnnotationInput, 'annotation_type' | 'coordinates' | 'area' | 'bbox'> & { label_id: number };

export interface CvatFrame {
  frame: number;
  name: string;
  width: number;
  height: number;
  shapes: Shape[];
  unsupported: number;
}

export interface CvatTask extends CvatLink {
  name: string;
  server_version: string;
  account: string;
  revision: string;
  frames: CvatFrame[];
  unsupported_task_items: number;
  labels: { id: number; name: string }[];
  jobs: { id: number; state?: string }[];
}

async function cvatRequest<T>(projectId: string, action: string, data: object): Promise<T> {
  const response = await apiFetch(`/projects/${encodeURIComponent(projectId)}/cvat/${action}`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  });
  return readApiJson(response);
}

export const connectCvatTask = (projectId: string, credentials: CvatCredentials) =>
  cvatRequest<CvatTask>(projectId, 'task', credentials);

export const checkCvatRevision = (projectId: string, credentials: CvatCredentials, revision: string) =>
  cvatRequest(projectId, 'check-revision', { ...credentials, revision });

export async function readCvatLink(projectId: string): Promise<CvatLink | null> {
  const bridge = desktopBridge();
  const raw = bridge ? await bridge.readCvatLink(projectId) : localStorage.getItem(`visionstudio.cvat.${projectId}`);
  if (!raw) return null;
  const value = JSON.parse(raw) as CvatLink;
  if (typeof value?.server !== 'string' || !Number.isInteger(value.task_id) || value.task_id < 1) return null;
  return value;
}

export async function saveCvatLink(projectId: string, { server, task_id }: CvatLink): Promise<void> {
  const value = JSON.stringify({ server, task_id });
  const bridge = desktopBridge();
  if (bridge) await bridge.writeCvatLink(projectId, value);
  else localStorage.setItem(`visionstudio.cvat.${projectId}`, value);
}

export async function openCvatJob(task: CvatLink, jobId: number): Promise<void> {
  const url = `${task.server}/tasks/${task.task_id}/jobs/${jobId}`;
  const bridge = desktopBridge();
  if (bridge) await bridge.openCvatJob(url);
  else window.open(url, '_blank', 'noopener,noreferrer');
}
