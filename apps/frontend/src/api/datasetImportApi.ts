import { apiFetch, readApiJson } from './apiClient';

export interface ImportEntry {
  name: string;
  status: 'ready' | 'skipped' | 'duplicate' | 'imported';
  reason?: string;
  width?: number;
  height?: number;
  orientation?: number;
}

export interface ImportSession {
  id: string;
  created_at: string;
  remaining: number;
  entries: ImportEntry[];
}

async function importRequest<T>(projectId: string, action: string, init?: RequestInit): Promise<T> {
  const response = await apiFetch(`/projects/${encodeURIComponent(projectId)}/imports${action}`, init);
  return readApiJson(response);
}

export function previewImport(projectId: string, files: FileList) {
  const data = new FormData();
  Array.from(files).forEach((file) => data.append('files', file, file.webkitRelativePath || file.name));
  return importRequest<ImportSession>(projectId, '/preview', { method: 'POST', body: data });
}

export const listImports = (projectId: string) => importRequest<ImportSession[]>(projectId, '');

export const applyImportBatch = (projectId: string, sessionId: string) =>
  importRequest<ImportSession>(projectId, `/${encodeURIComponent(sessionId)}/apply`, { method: 'POST' });

export interface CocoImportReport {
  categories: { id: string; name: string; class_id: string | null }[];
  images: {
    image_id: number; filename: string; media_id: string | null; ready: number; duplicates: number;
    issues: { annotation_id: number; reason: string }[]; reason: string | null;
  }[];
  orphan_annotations: number[];
  ready: number;
  revision?: string;
  imported?: number;
}

export async function importCocoAnnotations(
  projectId: string, file: File, mapping: Record<string, string | null>, revision?: string,
): Promise<CocoImportReport> {
  const body = new FormData();
  body.set('file', file);
  body.set('mapping', JSON.stringify(mapping));
  if (revision) body.set('revision', revision);
  const path = `/projects/${encodeURIComponent(projectId)}/annotation-imports/coco/${revision ? 'apply' : 'preview'}`;
  const response = await apiFetch(path, { method: 'POST', body });
  return readApiJson(response);
}
