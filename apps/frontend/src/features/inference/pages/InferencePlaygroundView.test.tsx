import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { InferencePlaygroundView } from './InferencePlaygroundView';
import { fetchProjectMedia } from '@/features/media/api/mediaApi';
import { fetchModels, inferStoredMedia, inferUpload, sendToLabeling } from '@/services/studioApi';
import type { MediaAsset } from '@vision-studio/shared-types';
import type { InferenceResult } from '@/services/studioApi';

vi.mock('@/features/media/api/mediaApi', async (importOriginal) => ({
  ...await importOriginal<typeof import('@/features/media/api/mediaApi')>(),
  fetchProjectMedia: vi.fn(),
}));
vi.mock('@/services/studioApi', () => ({
  fetchModels: vi.fn(), inferStoredMedia: vi.fn(), inferUpload: vi.fn(), sendToLabeling: vi.fn(),
}));

const detections = [{
  class_id: 'class', class_name: 'Car', confidence: 0.9, bbox: { x: 4, y: 5, w: 20, h: 30 },
}, {
  class_id: 'class', class_name: 'Car', confidence: 0.1, bbox: { x: 8, y: 10, w: 20, h: 30 },
}];

const real: InferenceResult = {
  execution_mode: 'real', detections, labeling_receipt: 'receipt', latency_ms: 4,
};

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(fetchModels).mockResolvedValue([]);
  vi.mocked(fetchProjectMedia).mockResolvedValue([
    { id: 'first', filename: 'first.png' } as MediaAsset,
    { id: 'second', filename: 'second.png' } as MediaAsset,
  ]);
});

async function chooseImage() {
  await screen.findByRole('option', { name: 'first.png' });
  fireEvent.change(screen.getByRole('combobox', { name: 'Stored image' }), { target: { value: 'first' } });
}

describe('prediction provenance', () => {
  it('compares both models on the same image and filters both overlays', async () => {
    const common = { project_id: 'project', training_run_id: 'run', created_at: '', updated_at: '' };
    vi.mocked(fetchModels).mockResolvedValue([
      { ...common, id: 'primary', version: 1, stage: 'Production' },
      { ...common, id: 'comparison', version: 2, stage: 'Staging' },
    ]);
    vi.mocked(inferStoredMedia).mockResolvedValueOnce(real).mockResolvedValueOnce({
      ...real, latency_ms: 12, detections: [{
        ...detections[0], confidence: 0.5, bbox: { x: -5, y: 20, w: 25, h: 15 },
      }],
    });
    render(<InferencePlaygroundView projectId="project" />);
    await chooseImage();
    fireEvent.change(screen.getByRole('combobox', { name: 'Model' }), { target: { value: 'primary' } });
    fireEvent.change(screen.getByRole('combobox', { name: 'Comparison model' }), { target: { value: 'comparison' } });
    fireEvent.click(screen.getByRole('button', { name: 'Run on image' }));
    const primary = await screen.findByRole('figure', { name: 'Primary predictions' });
    const comparison = screen.getByRole('figure', { name: /Comparison predictions/ });
    const images = [within(primary).getByRole('img'), within(comparison).getByRole('img')];
    expect(images[0].getAttribute('src')).toMatch(/\/media\/first\/file$/);
    expect(images[0].getAttribute('src')).toBe(images[1].getAttribute('src'));
    for (const image of images) {
      Object.defineProperties(image, { naturalWidth: { value: 100 }, naturalHeight: { value: 100 } });
      fireEvent.load(image);
    }
    expect(vi.mocked(inferStoredMedia).mock.calls).toEqual([['first', 'primary', false], ['first', 'comparison', false]]);
    expect(within(primary).getByTestId('prediction-box')).toHaveStyle({ left: '4%', width: '20%' });
    expect(within(comparison).getByTestId('prediction-box')).toHaveStyle({ left: '0%', width: '20%' });
    fireEvent.change(screen.getByRole('slider', { name: /Minimum confidence/ }), { target: { value: '0.65' } });
    expect(within(primary).getByTestId('prediction-box')).toBeInTheDocument();
    expect(within(comparison).queryByTestId('prediction-box')).not.toBeInTheDocument();
  });

  it('requests demo explicitly and shows a preview with saving unavailable', async () => {
    vi.mocked(inferStoredMedia).mockResolvedValue({ ...real, execution_mode: 'demo', labeling_receipt: null });
    render(<InferencePlaygroundView projectId="project" />);
    await chooseImage();
    fireEvent.click(screen.getByRole('checkbox', { name: 'Demo predictions' }));
    fireEvent.click(screen.getByRole('button', { name: 'Run on image' }));
    expect(await screen.findByText(/Simulated predictions · Preview only/)).toBeInTheDocument();
    expect(inferStoredMedia).toHaveBeenCalledWith('first', undefined, true);
    expect(screen.queryByRole('button', { name: 'Send to labeling' })).not.toBeInTheDocument();
  });

  it('passes exact issued detections and clears the result when the selected image changes', async () => {
    vi.mocked(inferStoredMedia).mockResolvedValue(real);
    vi.mocked(sendToLabeling).mockResolvedValue([]);
    render(<InferencePlaygroundView projectId="project" />);
    await chooseImage();
    fireEvent.click(screen.getByRole('button', { name: 'Run on image' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Send to labeling' }));
    await waitFor(() => expect(sendToLabeling).toHaveBeenCalledWith('first', detections, 0.3, 'receipt'));
    expect(await screen.findByRole('status')).toHaveTextContent('pre-labels');
    fireEvent.change(screen.getByRole('combobox', { name: 'Stored image' }), { target: { value: 'second' } });
    expect(screen.queryByText(/Real model predictions/)).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Send to labeling' })).not.toBeInTheDocument();
  });

  it('clears stored-image results on upload and reports inference errors visibly', async () => {
    vi.mocked(inferStoredMedia).mockResolvedValue(real);
    vi.mocked(inferUpload).mockResolvedValue({ ...real, labeling_receipt: null });
    render(<InferencePlaygroundView projectId="project" />);
    await chooseImage();
    fireEvent.click(screen.getByRole('button', { name: 'Run on image' }));
    await screen.findByRole('button', { name: 'Send to labeling' });
    fireEvent.change(screen.getByLabelText('Upload inference image'), {
      target: { files: [new File(['image'], 'uploaded.png', { type: 'image/png' })] },
    });
    expect(await screen.findByText(/uploaded.png · Real model predictions/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Send to labeling' })).not.toBeInTheDocument();

    vi.mocked(inferStoredMedia).mockRejectedValue(new Error('Install Ultralytics and PyTorch.'));
    fireEvent.click(screen.getByRole('button', { name: 'Run on image' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Install Ultralytics and PyTorch.');
    expect(screen.queryByText(/Real model predictions/)).not.toBeInTheDocument();
    expect(sendToLabeling).not.toHaveBeenCalled();
  });
});
