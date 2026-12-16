import { apiFetch, apiJson } from '@/services/apiClient';

export interface GeoBounds {
  west: number;
  south: number;
  east: number;
  north: number;
}

export interface GeoReference extends GeoBounds {
  media_id: string;
  source_metadata?: RasterMetadata;
}

export interface RasterMetadata {
  format: string;
  crs: string;
  affine: number[];
  pixel_size: [number, number];
  rotated: boolean;
  nodata: (number | string | null)[];
  original_dimensions: [number, number];
  display_dimensions: [number, number];
  display_crs: 'EPSG:4326';
  display_affine: number[];
  georeference: 'world_file' | 'embedded';
  sha256: string;
  stac?: {
    catalog: string;
    collection: string;
    item_id: string;
    asset: string;
    license: string | null;
    datetime: string | null;
    footprint: unknown;
    retrieved_at: string;
  };
}

export interface RasterInput {
  file: File;
  worldFile?: File;
  epsg?: string;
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

function requestRaster<T>(projectId: string, input: RasterInput, preview: boolean) {
  const data = new FormData();
  data.set('file', input.file);
  if (input.worldFile) data.set('world_file', input.worldFile);
  if (input.epsg) data.set('epsg', input.epsg);
  return apiJson<T>(`${projectPath(projectId)}/raster?preview=${preview}`, { method: 'POST', body: data });
}

export const previewRaster = (projectId: string, input: RasterInput) =>
  requestRaster<{ bounds: GeoBounds; metadata: RasterMetadata; preview_png: string }>(projectId, input, true);

export const importRaster = (projectId: string, input: RasterInput) =>
  requestRaster<{ media_id: string }>(projectId, input, false);

export interface StacSearch {
  collection: string;
  bounds: GeoBounds;
  start: string;
  end: string;
  max_cloud: number;
}

export interface StacItem {
  id: string;
  collection: string;
  title: string | null;
  datetime: string | null;
  platform: string | null;
  cloud: number | null;
  license: string | null;
  assets: { key: string; title: string }[];
}

interface StacSelection {
  collection: string;
  item_id: string;
  asset: string;
  bounds: GeoBounds;
}

export const searchStac = (projectId: string, input: StacSearch) =>
  apiJson<{ items: StacItem[]; more: boolean }>(`${projectPath(projectId)}/stac/search`, { method: 'POST', body: JSON.stringify(input) });

export const previewStacRaster = (projectId: string, selection: StacSelection) =>
  apiJson<{ bounds: GeoBounds; metadata: RasterMetadata; preview_png: string }>(`${projectPath(projectId)}/stac/raster?preview=true`, {
    method: 'POST', body: JSON.stringify(selection),
  });

export const importStacRaster = (projectId: string, selection: StacSelection) =>
  apiJson<{ media_id: string }>(`${projectPath(projectId)}/stac/raster?preview=false`, {
    method: 'POST', body: JSON.stringify(selection),
  });
