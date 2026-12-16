import { apiJson as req } from '@/services/apiClient';

export interface CameraModel {
  id: string;
  project_id: string;
  name: string;
  rtsp_url: string;
  has_credentials: boolean;
  last_snapshot_at?: string;
  created_at: string;
}

export const listCameras = (projectId: string) =>
  req<CameraModel[]>(`/projects/${projectId}/cameras`);

export const createCamera = (
  projectId: string,
  data: { name: string; rtsp_url: string; username?: string; password?: string }
) =>
  req<CameraModel>(`/projects/${projectId}/cameras`, {
    method: 'POST',
    body: JSON.stringify(data),
  });

export const grabCameraSnapshot = (cameraId: string) =>
  req<{ camera_id: string; media_id: string; snapshot_path: string; width: number; height: number }>(
    `/cameras/${cameraId}/snapshot`,
    { method: 'POST' }
  );
