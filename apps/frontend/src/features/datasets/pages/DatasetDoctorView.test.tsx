import { fireEvent, render, screen, within } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { advanceDatasetDoctorScan, fetchDatasetDoctor, mergeCaptureGroups, resetDatasetDoctorScan, type DoctorReport } from '@/features/datasets/api/datasetDoctorApi';
import { DatasetDoctorView } from './DatasetDoctorView';

vi.mock('@/features/datasets/api/datasetDoctorApi', () => ({
  fetchDatasetDoctor: vi.fn(), mergeCaptureGroups: vi.fn(),
  resetDatasetDoctorScan: vi.fn(), advanceDatasetDoctorScan: vi.fn(),
}));

it('opens a missing image and merges a candidate pair from the comparison', async () => {
  const report: DoctorReport = {
    images: [
      { id: 'a', filename: 'First.png', capture_group: null, split: 'train' },
      { id: 'b', filename: 'Second.png', capture_group: null, split: 'val' },
    ],
    class_counts: [{ label: 'Roof', count: 0 }], missing: ['a'], missing_count: 1,
    pairs: [{ a: 'a', b: 'b', reasons: ['visual'], distance: 2, leakage: true }],
    pair_count: 1, leakage_count: 1, image_count: 2, scanned: 2,
    version: { id: 'v1', number: 1, sha256: 'hash', train_ratio: 0.8, holdout_ratio: 0.1 },
  };
  vi.mocked(fetchDatasetDoctor).mockResolvedValue(report);
  vi.mocked(mergeCaptureGroups).mockResolvedValue({ capture_group: 'review', image_count: 2 });
  const open = vi.fn();
  render(<DatasetDoctorView projectId="p1" onOpenImage={open} onOpenProjects={vi.fn()} />);
  const missing = await screen.findByRole('region', { name: 'Missing labels (1)' });
  fireEvent.click(within(missing).getByRole('button', { name: 'First.png' }));
  expect(open).toHaveBeenCalledWith('a');
  fireEvent.change(screen.getByRole('combobox', { name: 'Show' }), { target: { value: 'leakage' } });
  fireEvent.click(screen.getByRole('button', { name: 'Merge capture groups for First.png and Second.png' }));
  expect(await screen.findByText('Saved capture group review for 2 images.')).toBeVisible();
  expect(mergeCaptureGroups).toHaveBeenCalledWith('p1', ...report.images);
});

it('runs the full Dataset Doctor scan in resumable batches', async () => {
  const report: DoctorReport = {
    images: [], class_counts: [], missing: [], missing_count: 0,
    pairs: [], pair_count: 0, leakage_count: 0, image_count: 2, scanned: 0,
    version: null,
  };
  vi.mocked(fetchDatasetDoctor).mockResolvedValue(report);
  vi.mocked(resetDatasetDoctorScan).mockResolvedValue({
    ...report,
    scan: { id: 'scan', cursor: 0, status: 'running', image_count: 2 },
  });
  vi.mocked(advanceDatasetDoctorScan).mockResolvedValue({
    ...report,
    scanned: 2,
    scan: { id: 'scan', cursor: 2, status: 'completed', image_count: 2 },
  });

  render(<DatasetDoctorView projectId="p1" onOpenImage={vi.fn()} onOpenProjects={vi.fn()} />);
  fireEvent.click(await screen.findByRole('button', { name: 'Run full resumable scan' }));
  expect(await screen.findByText('Full scan completed across 2 images.')).toBeVisible();
  expect(resetDatasetDoctorScan).toHaveBeenCalledWith('p1');
  expect(advanceDatasetDoctorScan).toHaveBeenCalledWith('p1');
});
