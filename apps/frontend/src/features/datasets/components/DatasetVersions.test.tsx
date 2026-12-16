import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import {
  createDatasetSlice,
  createDatasetVersion,
  fetchDatasetSlices,
  fetchDatasetVersions,
} from '@/services/studioApi';
import { DatasetVersions } from './DatasetVersions';

vi.mock('@/services/studioApi', () => ({
  createDatasetVersion: vi.fn(),
  fetchDatasetVersions: vi.fn(),
  createDatasetSlice: vi.fn(),
  fetchDatasetSlices: vi.fn(),
}));

const version = {
  id: 'dataset', project_id: 'project', version: 1, image_count: 2, annotation_count: 3,
  sha256: 'frozen-checksum', train_ratio: 0.8, holdout_ratio: 0.1, created_at: '2026-11-19T00:00:00Z',
};

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(fetchDatasetVersions).mockResolvedValue([]);
  vi.mocked(fetchDatasetSlices).mockResolvedValue([]);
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

it('creates a named slice on the selected snapshot', async () => {
  vi.mocked(fetchDatasetVersions).mockResolvedValue([version]);
  vi.mocked(fetchDatasetSlices).mockResolvedValue([]);
  vi.mocked(createDatasetSlice).mockResolvedValue({
    id: 'slice',
    project_id: 'project',
    dataset_version_id: 'dataset',
    name: 'Night small',
    filters: { split: 'val', capture_group: 'night', object_size: 'small' },
    media_ids: ['media-1'],
    sha256: 'slice-digest',
    created_at: '2026-11-19T00:00:00Z',
  });
  render(<DatasetVersions projectId="project" />);
  fireEvent.click(await screen.findByRole('button', { name: /v1 · 2 imgs/ }));
  fireEvent.change(screen.getByRole('textbox', { name: 'Slice name' }), { target: { value: 'Night small' } });
  fireEvent.change(screen.getByRole('combobox', { name: 'Slice split' }), { target: { value: 'val' } });
  fireEvent.change(screen.getByRole('textbox', { name: 'Slice capture group' }), { target: { value: 'night' } });
  fireEvent.change(screen.getByRole('combobox', { name: 'Slice object size' }), { target: { value: 'small' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save slice' }));
  await waitFor(() => expect(createDatasetSlice).toHaveBeenCalledWith('project', 'dataset', {
    name: 'Night small',
    split: 'val',
    capture_group: 'night',
    object_size: 'small',
  }));
});
