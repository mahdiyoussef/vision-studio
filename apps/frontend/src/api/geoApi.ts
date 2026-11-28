import { apiFetch, apiJson } from './apiClient';

export interface GeoBounds {
  west: number;
  south: number;
  east: number;
  north: number;
}

export interface GeoReference extends GeoBounds {
  media_id: string;
}

const projectPath = (projectId: string) => `/projects/${encodeURIComponent(projectId)}/geo`;
const imagePath = (projectId: string, mediaId: string) => `${projectPath(projectId)}/media/${encodeURIComponent(mediaId)}`;

export const fetchGeoReferences = (projectId: string, signal?: AbortSignal) =>
  apiJson<GeoReference[]>(projectPath(projectId), { signal });

export const saveGeoReference = (projectId: string, mediaId: string, bounds: GeoBounds) =>
  apiJson<GeoReference>(imagePath(projectId, mediaId), { method: 'PUT', body: JSON.stringify(bounds) });

export async function deleteGeoReference(projectId: string, mediaId: string) {
  await apiFetch(imagePath(projectId, mediaId), { method: 'DELETE' });
}
