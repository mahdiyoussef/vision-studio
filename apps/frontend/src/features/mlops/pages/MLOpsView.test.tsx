import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { fetchTrainingRuns, type TrainingRun } from '@/features/training/api/trainingApi';
import {
  fetchBenchmarks, fetchConfusionMatrix, fetchModelCard, fetchModels, fetchPRCurve, fetchPredictionErrors,
  fetchReleasePolicy, rollbackModel, runBenchmark, saveReleasePolicy, type BenchmarkResult, type ModelVersion,
} from '@/services/studioApi';
import { MLOpsView } from './MLOpsView';

vi.mock('@/services/studioApi', async (importOriginal) => ({
  ...await importOriginal<typeof import('@/services/studioApi')>(),
  fetchBenchmarks: vi.fn(), fetchModels: vi.fn(), runBenchmark: vi.fn(), fetchModelCard: vi.fn(),
  rollbackModel: vi.fn(), fetchConfusionMatrix: vi.fn(), fetchPredictionErrors: vi.fn(), fetchPRCurve: vi.fn(),
  fetchReleasePolicy: vi.fn(), saveReleasePolicy: vi.fn(),
}));
vi.mock('@/features/training/api/trainingApi', async (importOriginal) => ({
  ...await importOriginal<typeof import('@/features/training/api/trainingApi')>(),
  fetchTrainingRuns: vi.fn(),
}));
vi.mock('@/features/datasets/components/DatasetVersions', () => ({
  DatasetVersions: ({ onOpenImage }: { onOpenImage?: (mediaId: string, annotationId?: string) => void }) => (
    onOpenImage && <button onClick={() => onOpenImage('image-1', 'annotation-1')}>Open changed annotation</button>
  ),
}));
vi.mock('@/features/datasets/components/DatasetHealth', () => ({ DatasetHealth: () => null }));

const run: TrainingRun = {
  id: 'real-run', project_id: 'project', name: 'Traffic run', model_variant: 'yolov8n',
  status: 'completed', execution_mode: 'real', metrics_history: [], config_yaml: 'epochs: 1',
  created_at: '', updated_at: '',
};
const measured: BenchmarkResult = {
  id: 'bench', training_run_id: run.id, model_version_id: null, format: 'onnx', device: 'cpu',
  map50: 0.74, map50_95: 0.52, latency_ms: 12, size_mb: 3, measurement_status: 'measured',
  dataset_sha256: 'frozen-digest', runtime: 'ONNX Runtime test (CPU)', validation_images: 6,
};
const staged: ModelVersion = {
  id: 'candidate', project_id: 'project', training_run_id: run.id, version: 2,
  stage: 'Staging', created_at: '', updated_at: '',
};

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(fetchTrainingRuns).mockResolvedValue([
    run, { ...run, id: 'demo-run', name: 'Simulated run', execution_mode: 'demo' },
  ]);
  vi.mocked(fetchModels).mockResolvedValue([staged]);
  vi.mocked(fetchBenchmarks).mockResolvedValue([
    { ...measured, id: 'old', map50: 0.991, measurement_status: 'unverified' },
  ]);
  vi.mocked(fetchReleasePolicy).mockResolvedValue({
    min_map50: null, min_map50_95: null, max_latency_ms: null, max_size_mb: null,
  });
});

it('uses measured results to enable promotion and keeps historical scores out of the benchmark table', async () => {
  vi.mocked(runBenchmark).mockResolvedValue([measured]);
  render(<MLOpsView projectId="project" />);
  expect(await screen.findByRole('button', { name: 'Promote' })).toBeDisabled();
  await screen.findByText('Unverified historical records (1)');
  const select = screen.getByRole('combobox', { name: 'Training run to benchmark' });
  expect(within(select).queryByRole('option', { name: 'Simulated run' })).not.toBeInTheDocument();
  fireEvent.change(select, { target: { value: run.id } });
  fireEvent.click(screen.getByRole('button', { name: 'Measure ONNX on CPU' }));
  expect(runBenchmark).toHaveBeenCalledWith('project', run.id);
  const table = await screen.findByRole('table', { name: 'Measured CPU benchmarks' });
  expect(table).toHaveTextContent('0.740');
  expect(table).toHaveTextContent('6 images');
  expect(table).toHaveTextContent('ONNX Runtime test (CPU)');
  expect(table).not.toHaveTextContent('0.991');
  expect(screen.getByRole('button', { name: 'Promote' })).toBeEnabled();
});

it('opens the image and annotation selected in the dataset diff', async () => {
  const openImage = vi.fn();
  render(<MLOpsView projectId="project" onOpenImage={openImage} />);
  await screen.findByRole('button', { name: 'Promote' });
  fireEvent.click(screen.getByRole('button', { name: 'Open changed annotation' }));
  expect(openImage).toHaveBeenCalledWith('image-1', 'annotation-1');
});

it('evaluates the reserved holdout through its explicit action and labels the result', async () => {
  vi.mocked(runBenchmark).mockResolvedValue([{
    ...measured, id: 'holdout-bench', evaluation_split: 'holdout',
    evaluation_images: 1, dataset_version_id: 'dataset-v1',
  }]);
  render(<MLOpsView projectId="project" />);
  const select = await screen.findByRole('combobox', { name: 'Training run to benchmark' });
  fireEvent.change(select, { target: { value: run.id } });
  fireEvent.click(screen.getByRole('button', { name: 'Evaluate reserved holdout' }));
  expect(runBenchmark).toHaveBeenCalledWith('project', run.id, 'holdout');
  const table = await screen.findByRole('table', { name: 'Measured CPU benchmarks' });
  expect(table).toHaveTextContent('Holdout');
  expect(table).toHaveTextContent('1 images');
});

it('saves release limits through a labeled, keyboard-submittable form', async () => {
  vi.mocked(saveReleasePolicy).mockImplementation(async (_projectId, policy) => policy);
  render(<MLOpsView projectId="project" />);
  const minimum = await screen.findByRole('spinbutton', { name: 'Minimum mAP50' });
  fireEvent.change(minimum, { target: { value: '0.8' } });
  const form = screen.getByRole('form', { name: 'Release quality policy' });
  fireEvent.submit(form);
  expect(saveReleasePolicy).toHaveBeenCalledWith('project', {
    min_map50: 0.8, min_map50_95: null, max_latency_ms: null, max_size_mb: null,
  });
  expect(await screen.findByRole('status')).toHaveTextContent('Release quality policy saved.');
});

it('opens a saved validation error in labeling from its accessible control', async () => {
  const openImage = vi.fn();
  vi.mocked(fetchConfusionMatrix).mockResolvedValue({
    training_run_id: run.id, classes: ['car'], curve_classes: ['car'], matrix: [[0]],
    background_row: [1], background_col: [1],
  });
  vi.mocked(fetchPRCurve).mockResolvedValue({ class_name: 'car', auc: 0, points: [{ recall: 0, precision: 0 }] });
  vi.mocked(fetchPredictionErrors).mockResolvedValue({
    confidence_threshold: 0.25, iou_threshold: 0.5,
    images: [{ image_id: 1, filename: 'street.png', media_id: 'media', false_positives: { car: 1 }, misses: { car: 1 } }],
  });
  render(<MLOpsView projectId="project" onOpenImage={openImage} />);
  const matrix = (await screen.findAllByRole('button', { name: 'Matrix' }))[0];
  fireEvent.click(matrix);
  expect(await screen.findByRole('dialog', { name: 'Validation results · Traffic run' })).toBeInTheDocument();
  expect(await screen.findByText('False positives · car (1)')).toBeInTheDocument();
  expect(screen.getByText('Misses · car (1)')).toBeInTheDocument();
  const link = screen.getByRole('button', { name: 'Open street.png in labeling' });
  fireEvent.click(link);
  expect(openImage).toHaveBeenCalledWith('media');
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
});

it('shows registry provenance and requires an explicit rollback confirmation', async () => {
  const production = { ...staged, stage: 'Production' };
  vi.mocked(fetchModels).mockResolvedValue([production]);
  vi.mocked(fetchModelCard).mockResolvedValue({
    model: production, run_name: run.name, dataset_sha256: 'frozen-digest',
    checkpoint_sha256: 'weights-digest', artifact_sha256: 'export-digest', evaluation: measured,
    history: [{
      model_id: production.id, replaced_model_id: 'earlier', evaluation_id: measured.id,
      from_stage: 'Staging', to_stage: 'Production', action: 'promoted', created_at: '2025-01-01T00:00:00Z',
      release_evidence: {
        artifact_sha256: 'export-digest', policy: { min_map50: 0.7 },
        checks: { min_map50: { limit: 0.7, measured: 0.74, passed: true } }, passed: true,
      },
    }],
    rollback_model_id: 'earlier',
  });
  vi.mocked(rollbackModel).mockRejectedValueOnce(new Error('The archived artifact failed verification.'))
    .mockResolvedValueOnce({ ...production, id: 'earlier' });
  render(<MLOpsView projectId="project" />);
  fireEvent.click(await screen.findByRole('button', { name: 'Model card' }));
  expect(await screen.findByText('export-digest')).toBeInTheDocument();
  expect(screen.getByText('Promoted · Staging → Production')).toBeInTheDocument();
  expect(screen.getByLabelText('Promotion release evidence')).toHaveTextContent('min_map50: 0.74 (limit 0.7)');
  fireEvent.click(screen.getByRole('button', { name: 'Restore previous Production model' }));
  expect(rollbackModel).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'Confirm rollback' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('failed verification');
  fireEvent.click(screen.getByRole('button', { name: 'Confirm rollback' }));
  expect(rollbackModel).toHaveBeenCalledTimes(2);
  expect(rollbackModel).toHaveBeenLastCalledWith(production.id);
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
});
