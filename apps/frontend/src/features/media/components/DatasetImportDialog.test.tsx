import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { previewVideoImport } from '@/features/media/api/datasetImportApi';
import { DatasetImportDialog } from './DatasetImportDialog';

vi.mock('@/features/media/api/datasetImportApi', () => ({
  listImports: vi.fn().mockResolvedValue([]),
  previewImport: vi.fn(),
  previewVideoImport: vi.fn(),
  applyImportBatch: vi.fn(),
}));

it('scans video frames keyboard-accessibly and shows their resumable receipt', async () => {
  vi.mocked(previewVideoImport).mockResolvedValue({
    id: 'video-session',
    created_at: '',
    remaining: 3,
    entries: [{
      name: 'clip-frame-000001.jpg',
      status: 'ready',
      sha256: 'frame-digest',
      source_lineage: {
        kind: 'video',
        source_name: 'clip.mp4',
        source_sha256: 'source-digest',
        frame_index: 0,
        timestamp_seconds: 0,
        fps: 30,
        every_seconds: 1,
      },
    }],
    receipt: {
      version: 1,
      kind: 'video',
      every_seconds: 1,
      frame_count: 3,
      source_sha256: 'source-digest',
    },
    skipped_bytes: 0,
  });

  render(
    <DatasetImportDialog
      projectId="project"
      open
      onClose={vi.fn()}
      onImported={vi.fn()}
    />,
  );
  const file = new File(['video'], 'clip.mp4', { type: 'video/mp4' });
  fireEvent.change(screen.getByRole('spinbutton', { name: 'Video sample interval' }), { target: { value: '2.5' } });
  fireEvent.change(screen.getByLabelText('Video file'), { target: { files: [file] } });

  await waitFor(() => expect(previewVideoImport).toHaveBeenCalledWith(
    'project',
    file,
    2.5,
    { source: undefined, license: undefined, capture_group: undefined, split_hint: undefined },
  ));
  expect(await screen.findByText(/frame 0 · 0.000 s/)).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Choose video' })).toBeEnabled();
});
