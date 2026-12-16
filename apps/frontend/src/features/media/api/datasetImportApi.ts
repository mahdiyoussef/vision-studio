import { apiFetch, readApiJson } from '@/services/apiClient';

export interface ImportEntry {
  name: string;
  status: 'ready' | 'skipped' | 'duplicate' | 'imported';
  reason?: string;
  width?: number;
  height?: number;
  orientation?: number;
  sha256?: string;
  stored_sha256?: string;
  media_id?: string;
  byte_size?: number;
  capture_group?: string;
  split_hint?: 'train' | 'validation' | 'test';
  source_lineage?: {
    kind: 'video';
    source_name: string;
    source_sha256: string;
    frame_index: number;
    timestamp_seconds: number;
    fps: number;
    every_seconds: number;
  };
}

export interface IntakeMetadata {
  source?: string;
  license?: string;
  capture_group?: string;
  split_hint?: ImportEntry['split_hint'];
}

export interface ImportSession {
  id: string;
  created_at: string;
  remaining: number;
  entries: ImportEntry[];
  receipt: (IntakeMetadata & {
    version: 1;
    kind: 'files' | 'folder' | 'archive' | 'manifest' | 'video';
    every_seconds?: number;
    frame_count?: number;
    source_sha256?: string;
  }) | null;
  skipped_bytes: number;
}

async function importRequest<T>(projectId: string, action: string, init?: RequestInit): Promise<T> {
  const response = await apiFetch(`/projects/${encodeURIComponent(projectId)}/imports${action}`, init);
  return readApiJson(response);
}

export function previewImport(projectId: string, files: FileList | File[], metadata?: IntakeMetadata, manifest?: File) {
  const data = new FormData();
  Array.from(files).forEach((file) => data.append('files', file, file.webkitRelativePath || file.name));
  if (metadata) data.set('receipt', JSON.stringify(metadata));
  if (manifest) data.set('manifest', manifest);
  return importRequest<ImportSession>(projectId, '/preview', { method: 'POST', body: data });
}

export function previewVideoImport(projectId: string, file: File, everySeconds: number, metadata?: IntakeMetadata) {
  const data = new FormData();
  data.set('file', file);
  data.set('every_seconds', String(everySeconds));
  if (metadata) data.set('receipt', JSON.stringify(metadata));
  return importRequest<ImportSession>(projectId, '/video/preview', { method: 'POST', body: data });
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
