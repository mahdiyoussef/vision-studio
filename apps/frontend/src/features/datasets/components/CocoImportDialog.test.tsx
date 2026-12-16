import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { Project } from '@vision-studio/shared-types';
import { importCocoAnnotations, type CocoImportReport } from '@/features/media/api/datasetImportApi';
import { CocoImportDialog } from './CocoImportDialog';

vi.mock('@/features/media/api/datasetImportApi', () => ({ importCocoAnnotations: vi.fn() }));

it('requires a refreshed preview after mapping changes and reports exact losses', async () => {
  const project = {
    id: 'project', classes: [{ id: 'ped', name: 'Pedestrian' }],
  } as Project;
  const report: CocoImportReport = {
    categories: [{ id: '2', name: 'person', class_id: null }],
    images: [{
      image_id: 1, media_id: 'asset', filename: 'street.png', reason: null, ready: 0, duplicates: 1,
      issues: [{ annotation_id: 12, reason: 'RLE masks are unsupported.' }],
    }],
    orphan_annotations: [21], ready: 0, revision: 'first',
  };
  const mapped = { ...report, images: [{ ...report.images[0], ready: 1 }], ready: 1, revision: 'mapped' };
  vi.mocked(importCocoAnnotations).mockResolvedValueOnce(report).mockResolvedValueOnce(mapped)
    .mockResolvedValueOnce({ ...mapped, imported: 1, revision: undefined });
  const reload = vi.fn();
  render(<CocoImportDialog project={project} onClose={vi.fn()} onImported={reload} />);
  const file = new File(['{}'], 'annotations.json', { type: 'application/json' });
  fireEvent.change(screen.getByLabelText('COCO JSON file'), { target: { files: [file] } });
  fireEvent.click(screen.getByRole('button', { name: 'Preview annotation import' }));
  const category = await screen.findByRole('combobox', { name: 'COCO class person (2)' });
  expect(screen.getByText(/RLE masks are unsupported/)).toBeInTheDocument();
  expect(screen.getByText('1 annotations refer to missing image IDs')).toBeInTheDocument();
  fireEvent.change(category, { target: { value: 'ped' } });
  expect(screen.getByRole('button', { name: 'Import reviewed annotations' })).toBeDisabled();
  fireEvent.click(screen.getByRole('button', { name: 'Preview annotation import' }));
  await screen.findByText('1 annotations ready to import');
  fireEvent.click(screen.getByRole('button', { name: 'Import reviewed annotations' }));
  await screen.findByText('1 annotations imported');
  expect(importCocoAnnotations).toHaveBeenLastCalledWith('project', file, { '2': 'ped' }, 'mapped');
  expect(reload).toHaveBeenCalledWith(['asset']);
});
