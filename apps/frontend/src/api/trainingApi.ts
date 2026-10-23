const API_BASE_URL = 'http://127.0.0.1:8000';
const WS_BASE_URL = 'ws://127.0.0.1:8000';

export interface TrainingMetricPoint {
  epoch: number;
  box_loss: number;
  cls_loss: number;
  dfl_loss: number;
  map50: number;
  map50_95: number;
  precision?: number;
  recall?: number;
}

export interface TrainingRun {
  id: string;
  project_id: string;
  augmentation_recipe_id?: string;
  name: string;
  model_variant: string;
  status: 'queued' | 'running' | 'completed' | 'failed' | 'cancelled';
  config_yaml: string;
  metrics_history: TrainingMetricPoint[];
  checkpoint_path?: string;
  error_message?: string;
  created_at: string;
  updated_at: string;
}

export async function createTrainingRun(
  projectId: string,
  data: { name: string; model_variant: string; augmentation_recipe_id?: string; dataset_version_id?: string; config_yaml: string }
): Promise<TrainingRun> {
  const response = await fetch(`${API_BASE_URL}/projects/${projectId}/training-runs`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });

  if (!response.ok) {
    const err = await response.json().catch(() => ({ detail: 'Failed to launch training run' }));
    throw new Error(err.detail || 'Failed to launch training run');
  }

  return response.json();
}

export async function fetchTrainingRuns(projectId: string): Promise<TrainingRun[]> {
  const response = await fetch(`${API_BASE_URL}/projects/${projectId}/training-runs`);
  if (!response.ok) {
    throw new Error('Failed to fetch training runs');
  }
  return response.json();
}

export async function cancelTrainingRun(runId: string): Promise<{ id: string; status: string; message: string }> {
  const response = await fetch(`${API_BASE_URL}/training-runs/${runId}/cancel`, {
    method: 'POST',
  });
  if (!response.ok) {
    throw new Error('Failed to cancel training run');
  }
  return response.json();
}

export function subscribeToTrainingMetrics(
  runId: string,
  onMetric: (metric: TrainingMetricPoint) => void,
  onStatusChange?: (status: string, extra?: any) => void
): () => void {
  const ws = new WebSocket(`${WS_BASE_URL}/ws/training-runs/${runId}`);

  ws.onmessage = (event) => {
    try {
      const data = JSON.parse(event.data);
      if (data.type === 'metric') {
        onMetric(data.data);
      } else if (data.type === 'status') {
        onStatusChange?.(data.status, data);
      }
    } catch (e) {
      console.error('WebSocket parse error:', e);
    }
  };

  return () => {
    if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) {
      ws.close();
    }
  };
}
