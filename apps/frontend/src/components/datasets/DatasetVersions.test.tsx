import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { createDatasetVersion, fetchDatasetVersions } from '@/api/studioApi';
import { DatasetVersions } from './DatasetVersions';

vi.mock('@/api/studioApi', () => ({
  createDatasetVersion: vi.fn(),
  fetchDatasetVersions: vi.fn(),
}));

const version = {
  id: 'dataset', project_id: 'project', version: 1, image_count: 2, annotation_count: 3,
  sha256: 'frozen-checksum', train_ratio: 0.8, holdout_ratio: 0.1, created_at: '2026-11-19T00:00:00Z',
};

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(fetchDatasetVersions).mockResolvedValue([]);
});

it('captures and selects the pinned version', async () => {
  vi.mocked(fetchDatasetVersions).mockResolvedValueOnce([]).mockResolvedValueOnce([version]);
  vi.mocked(createDatasetVersion).mockResolvedValue(version);
  const select = vi.fn();
  render(<DatasetVersions projectId="project" onSelect={select} />);
  expect(screen.getByRole('button', { name: 'Capture project at training launch' })).toHaveAttribute('aria-pressed', 'true');
  expect(screen.getByRole('combobox', { name: 'Reserved holdout' })).toHaveValue('0.1');
  fireEvent.change(screen.getByRole('textbox', { name: 'Snapshot description' }), { target: { value: '  Baseline  ' } });
  fireEvent.click(screen.getByRole('button', { name: 'Snapshot' }));
  await waitFor(() => expect(select).toHaveBeenCalledWith(version));
  expect(createDatasetVersion).toHaveBeenCalledWith('project', 'Baseline', 0.8, 0.1);
  expect(screen.getByRole('button', { name: /v1 · 2 imgs/ })).toHaveAttribute('aria-pressed', 'true');
});

it('shows snapshot capture errors and keeps the description for retry', async () => {
  vi.mocked(createDatasetVersion).mockRejectedValue(new Error('Could not preserve source.png.'));
  render(<DatasetVersions projectId="project" />);
  const description = screen.getByRole('textbox', { name: 'Snapshot description' });
  fireEvent.change(description, { target: { value: 'Baseline' } });
  fireEvent.click(screen.getByRole('button', { name: 'Snapshot' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Could not preserve source.png.');
  expect(description).toHaveValue('Baseline');
  expect(screen.getByRole('button', { name: 'Snapshot' })).toBeEnabled();
});
