import { act, fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { TrainingConsoleView } from './TrainingConsoleView';
import { cancelTrainingRun, createTrainingRun, fetchTrainingRuns, subscribeToTrainingMetrics } from '@/features/training/api/trainingApi';
import type { TrainingRun } from '@/features/training/api/trainingApi';
import { ApiError } from '@/services/apiClient';

vi.mock('@/features/training/api/trainingApi', () => ({
  createTrainingRun: vi.fn(),
  fetchTrainingRuns: vi.fn(),
  cancelTrainingRun: vi.fn(),
  subscribeToTrainingMetrics: vi.fn(),
}));
vi.mock('@/features/augmentation/api/augmentationApi', () => ({ fetchAugmentationRecipes: vi.fn(async () => []) }));
vi.mock('@/services/studioApi', () => ({ fetchTrainingPresets: vi.fn(async () => []) }));
vi.mock('@/features/datasets/components/DatasetVersions', () => ({ DatasetVersions: () => null }));

const run: TrainingRun = {
  id: 'run', name: 'Example', project_id: 'project', config_yaml: 'epochs: 1',
  model_variant: 'yolov8n.pt', execution_mode: 'real', status: 'queued', metrics_history: [],
  created_at: '2026-11-19T17:00:00Z', updated_at: '2026-11-19T17:00:00Z',
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(fetchTrainingRuns).mockResolvedValue([]);
  vi.mocked(subscribeToTrainingMetrics).mockReturnValue(() => {});
});

it('defaults to real mode and shows backend failures in the active run', async () => {
  vi.mocked(createTrainingRun).mockImplementation(async () => {
    vi.mocked(fetchTrainingRuns).mockResolvedValue([run]);
    return run;
  });
  render(<TrainingConsoleView projectId="project" />);
  fireEvent.click(screen.getByRole('button', { name: /Launch background training job/i }));
  await screen.findAllByText('Real run');
  expect(createTrainingRun).toHaveBeenCalledWith('project', expect.objectContaining({ demo_mode: false }));
  const status = vi.mocked(subscribeToTrainingMetrics).mock.calls[0][2];
  act(() => status?.('failed', { error: 'Install Ultralytics and PyTorch.' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Install Ultralytics and PyTorch.');
});

it('submits demo mode only when selected and labels the simulated run', async () => {
  vi.mocked(createTrainingRun).mockImplementation(async () => {
    const demo = { ...run, execution_mode: 'demo' } as const;
    vi.mocked(fetchTrainingRuns).mockResolvedValue([demo]);
    return demo;
  });
  render(<TrainingConsoleView projectId="project" />);
  fireEvent.click(screen.getByRole('checkbox', { name: 'Demo training for practicing job controls' }));
  fireEvent.click(screen.getByRole('button', { name: /Launch demo training/i }));
  expect(await screen.findAllByText('Demo · Simulated')).not.toHaveLength(0);
  expect(createTrainingRun).toHaveBeenCalledWith('project', expect.objectContaining({ demo_mode: true }));
});

it('shows a rejected launch inline and keeps the draft for correction', async () => {
  vi.mocked(createTrainingRun).mockRejectedValue(new ApiError('Epochs must be a whole number.', 'validation_failed', 422));
  render(<TrainingConsoleView projectId="project" />);
  const name = screen.getByRole('textbox', { name: 'Run Name' });
  fireEvent.change(name, { target: { value: 'My draft run' } });
  const launch = screen.getByRole('button', { name: /Launch background training job/i });
  fireEvent.click(launch);
  expect(await screen.findByRole('alert')).toHaveTextContent('Epochs must be a whole number.');
  expect(name).toHaveValue('My draft run');
  expect(launch).toBeEnabled();
});

it('shows a recovered attempt and the actual cancellation result', async () => {
  const running = { ...run, status: 'running' } as const;
  vi.mocked(fetchTrainingRuns).mockResolvedValue([running]);
  vi.mocked(cancelTrainingRun).mockResolvedValue({ id: run.id, status: 'completed', message: 'Already completed' });
  render(<TrainingConsoleView projectId="project" />);
  await screen.findByRole('button', { name: 'Cancel Job' });

  const [, , status, connection] = vi.mocked(subscribeToTrainingMetrics).mock.calls[0];
  act(() => connection?.('reconnecting'));
  expect(screen.getByRole('status')).toHaveTextContent('Reconnecting to training progress');
  act(() => {
    connection?.('live');
    status?.('running', { attempt: 2, reset_metrics: true });
  });
  expect(screen.getByRole('status')).toHaveTextContent('Attempt 2');
  expect(screen.getByRole('button', { name: /Example/ })).toHaveAttribute('aria-pressed', 'true');
  fireEvent.click(screen.getByRole('button', { name: 'Cancel Job' }));
  expect(await screen.findAllByText('Completed')).not.toHaveLength(0);
});
