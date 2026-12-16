import { apiJson as req } from '@/services/apiClient';

import { WS_BASE_URL } from '@/services/runtimeOrigin';
import { apiJson } from '@/services/apiClient';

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
  attempt?: number;
  execution_mode: 'real' | 'demo' | 'unknown';
  metrics_history: TrainingMetricPoint[];
  checkpoint_path?: string;
  error_message?: string;
  created_at: string;
  updated_at: string;
}

export async function createTrainingRun(
  projectId: string,
  data: { name: string; model_variant: string; augmentation_recipe_id?: string; dataset_version_id?: string; config_yaml: string; demo_mode?: boolean }
): Promise<TrainingRun> {
  return apiJson(`/projects/${projectId}/training-runs`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
}

export interface TrainingPreflight {
  project_id: string;
  mode: 'real' | 'demo';
  model_variant: string;
  resolved_config: Record<string, unknown>;
  dataset_version_id?: string;
  split_counts: Record<string, number>;
  image_count: number;
  estimated_memory_mb: number;
  assumptions: string;
  issues: { code: string; message: string }[];
  ready: boolean;
}

export async function preflightTraining(projectId: string, data: {
  name: string;
  model_variant: string;
  augmentation_recipe_id?: string;
  dataset_version_id?: string;
  config_yaml: string;
  demo_mode?: boolean;
}) {
  return apiJson<TrainingPreflight>(`/projects/${projectId}/training-preflight`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
}

export async function fetchTrainingRuns(projectId: string): Promise<TrainingRun[]> {
  return apiJson(`/projects/${projectId}/training-runs`);
}

export async function cancelTrainingRun(runId: string): Promise<{ id: string; status: TrainingRun['status']; message: string }> {
  return apiJson(`/training-runs/${runId}/cancel`, {
    method: 'POST',
  });
}

export type TrainingStreamState = 'connecting' | 'live' | 'reconnecting' | 'unavailable';

interface TrainingStatusDetails {
  attempt?: number;
  error?: string | null;
  checkpoint_path?: string | null;
  reset_metrics?: boolean;
  metrics_history?: TrainingMetricPoint[];
}

type StreamEvent =
  | { type: 'status'; status: TrainingRun['status']; cursor?: number } & TrainingStatusDetails
  | { type: 'metric'; data: TrainingMetricPoint; cursor?: number };

const runStatuses = new Set(['queued', 'running', 'completed', 'failed', 'cancelled']);
const finiteNumber = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value);
const counter = (value: unknown): boolean => typeof value === 'number' && Number.isSafeInteger(value) && value >= 0;
const metricKeys = ['box_loss', 'cls_loss', 'dfl_loss', 'map50', 'map50_95', 'precision', 'recall'];

function validMetric(value: unknown): boolean {
  if (!value || typeof value !== 'object') return false;
  const point = value as Record<string, unknown>;
  return counter(point.epoch) && metricKeys.every((key) => point[key] === undefined || finiteNumber(point[key]));
}

function parseStreamEvent(data: unknown): StreamEvent {
  if (typeof data !== 'string') throw new Error('Invalid training event.');
  const event = JSON.parse(data) as StreamEvent | null;
  if (!event || (event.cursor !== undefined && !counter(event.cursor))) throw new Error('Invalid training event.');
  if (event.type === 'metric' && validMetric(event.data)) return event;
  if (event.type === 'status' && runStatuses.has(event.status) &&
      (event.attempt === undefined || counter(event.attempt)) &&
      (event.reset_metrics === undefined || typeof event.reset_metrics === 'boolean') &&
      (event.error == null || typeof event.error === 'string') &&
      (event.checkpoint_path == null || typeof event.checkpoint_path === 'string') &&
      (event.metrics_history === undefined || (Array.isArray(event.metrics_history) && event.metrics_history.every(validMetric)))) return event;
  throw new Error('Invalid training event.');
}

export function subscribeToTrainingMetrics(
  runId: string,
  onMetric: (metric: TrainingMetricPoint) => void,
  onStatusChange?: (status: TrainingRun['status'], extra?: TrainingStatusDetails) => void,
  onConnectionChange?: (state: TrainingStreamState) => void,
): () => void {
  let socket: WebSocket;
  let retry: ReturnType<typeof setTimeout> | undefined;
  let cursor: number | undefined;
  let retryDelay = 250;
  let stopped = false;
  let terminal = false;

  const connect = () => {
    const query = cursor === undefined ? '' : `?after=${cursor}`;
    socket = new WebSocket(`${WS_BASE_URL}/ws/training-runs/${encodeURIComponent(runId)}${query}`);
    socket.onopen = () => {
      if (!stopped) onConnectionChange?.('live');
    };
    socket.onmessage = (message) => {
      if (stopped) return;
      let event: StreamEvent;
      try {
        event = parseStreamEvent(message.data);
      } catch {
        terminal = true;
        onConnectionChange?.('unavailable');
        socket.close();
        return;
      }
      const snapshot = event.type === 'status' && Array.isArray(event.metrics_history);
      if (event.cursor !== undefined) {
        if (!snapshot && cursor !== undefined && event.cursor <= cursor) return;
        cursor = event.cursor;
      }
      retryDelay = 250;
      // Initial reads include metric messages for older consumers. The snapshot already covered them.
      if (event.type === 'metric') {
        if (event.cursor !== undefined || cursor === undefined) onMetric(event.data);
      } else {
        terminal = ['completed', 'failed', 'cancelled'].includes(event.status);
        onStatusChange?.(event.status, event);
      }
    };
    socket.onclose = ({ code }) => {
      if (stopped || terminal) return;
      if (code === 1008) {
        onConnectionChange?.('unavailable');
        return;
      }
      onConnectionChange?.('reconnecting');
      retry = setTimeout(connect, retryDelay);
      retryDelay = Math.min(retryDelay * 2, 4000);
    };
  };

  onConnectionChange?.('connecting');
  connect();

  return () => {
    stopped = true;
    clearTimeout(retry);
    if (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING) socket.close();
  };
}

export const fetchTrainingPresets = () => req<{ name: string; config: any; yaml: string }[]>(`/training/presets`);

export const fetchReproducibilitySnapshot = (runId: string) =>
  req<{ training_run_id: string; snapshot_data: any; created_at: string }>(`/training-runs/${runId}/snapshot`);

export const reRunFromSnapshot = (runId: string) =>
  req<any>(`/training-runs/${runId}/re-run`, { method: 'POST' });

export interface HPSearchData {
  search_id: string;
  project_id: string;
  status: string;
  completed_trials: number;
  total_trials: number;
  maximize_metric: string;
  best_params?: Record<string, any>;
  best_value?: number;
  trials: { trial_id: number; params: Record<string, any>; value: number; epoch: number }[];
}

export const startHPSearch = (
  projectId: string,
  searchSpace: Record<string, any>,
  nTrials = 10,
  maximizeMetric = 'val/mAP50'
) =>
  req<HPSearchData>(`/projects/${projectId}/hp-searches`, {
    method: 'POST',
    body: JSON.stringify({ search_space: searchSpace, n_trials: nTrials, maximize_metric: maximizeMetric }),
  });

export const fetchHPSearchStatus = (searchId: string) =>
  req<HPSearchData>(`/hp-searches/${searchId}/status`);
