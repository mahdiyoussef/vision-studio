import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import type { MediaAsset } from '@vision-studio/shared-types';
import { listCameras } from '@/services/studioApi';
import {
  advanceInferenceJob, createCameraJob, createImageJob, createVideoJob, getInferenceJob, listInferenceJobs,
  type InferenceJob,
} from '@/features/inference/api/inferenceJobsApi';
import { InferenceJobsPanel } from './InferenceJobsPanel';

vi.mock('@/services/studioApi', () => ({ listCameras: vi.fn() }));
vi.mock('@/features/inference/api/inferenceJobsApi', () => ({
  listInferenceJobs: vi.fn(), getInferenceJob: vi.fn(), advanceInferenceJob: vi.fn(),
  createCameraJob: vi.fn(), createImageJob: vi.fn(), createVideoJob: vi.fn(),
  inferenceFrameUrl: (_project: string, job: string, index: number) => `/jobs/${job}/frames/${index}`,
}));

const empty: InferenceJob = {
  id: 'saved', source: 'images', name: 'Two images', cursor: 0, total: 2,
  execution_mode: 'demo', model_version_id: null, training_run_id: null, created_at: '', results: [],
};
const one: InferenceJob = {
  ...empty, cursor: 1,
  results: [{ index: 0, name: 'First.png', media_id: 'first', has_frame: true, detections: [] }],
};
const two: InferenceJob = {
  ...one, cursor: 2,
  results: [...one.results, { index: 1, name: 'Second.png', error: 'File changed.' }],
};
const images = [{ id: 'first', filename: 'First.png' }, { id: 'second', filename: 'Second.png' }] as MediaAsset[];

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(listInferenceJobs).mockResolvedValue([]);
});

it('pauses after committing the current item and resumes from the stored cursor after reopening', async () => {
  vi.mocked(createImageJob).mockResolvedValue(empty);
  let finish!: (job: InferenceJob) => void;
  vi.mocked(advanceInferenceJob).mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }))
    .mockResolvedValueOnce(two);
  const panel = render(<InferenceJobsPanel projectId="project" models={[]} media={images} />);
  fireEvent.click(screen.getByRole('checkbox', { name: 'Simulate job predictions' }));
  fireEvent.click(screen.getByRole('checkbox', { name: 'First.png' }));
  fireEvent.click(screen.getByRole('checkbox', { name: 'Second.png' }));
  fireEvent.click(screen.getByRole('button', { name: 'Create inference job' }));
  const start = await screen.findByRole('button', { name: 'Start inference job' });
  expect(createImageJob).toHaveBeenCalledWith('project', { demo_mode: true, media_ids: ['first', 'second'], model_version_id: undefined });
  fireEvent.click(start);
  fireEvent.click(screen.getByRole('button', { name: 'Pause after current item' }));
  finish(one);
  await screen.findByRole('button', { name: 'Resume inference job' });
  expect(advanceInferenceJob).toHaveBeenCalledTimes(1);
  expect(screen.getByRole('img', { name: 'First.png' })).toHaveAttribute('src', '/jobs/saved/frames/0');

  panel.unmount();
  vi.mocked(listInferenceJobs).mockResolvedValue([one]);
  vi.mocked(getInferenceJob).mockResolvedValue(one);
  render(<InferenceJobsPanel projectId="project" models={[]} media={[]} />);
  await screen.findByRole('option', { name: 'Two images · 1/2 · demo' });
  fireEvent.change(screen.getByRole('combobox', { name: 'Saved inference job' }), { target: { value: 'saved' } });
  fireEvent.click(await screen.findByRole('button', { name: 'Resume inference job' }));
  expect(await screen.findByText('2 of 2 processed · Finished')).toBeInTheDocument();
  expect(advanceInferenceJob).toHaveBeenLastCalledWith('project', 'saved', 1);
  expect(screen.getByText('File changed.')).toBeInTheDocument();
});

it('creates typed video and camera jobs from their source-specific controls', async () => {
  vi.mocked(createVideoJob).mockResolvedValue({ ...empty, source: 'video' });
  vi.mocked(createCameraJob).mockResolvedValue({ ...empty, source: 'camera' });
  vi.mocked(listCameras).mockResolvedValue([{
    id: 'desk', project_id: 'project', name: 'Desk camera', rtsp_url: 'rtsp://example.test/cam',
    has_credentials: false, created_at: '',
  }]);
  render(<InferenceJobsPanel projectId="project" models={[]} media={[]} />);
  const file = new File(['video'], 'clip.mp4', { type: 'video/mp4' });
  fireEvent.change(screen.getByRole('combobox', { name: 'Job source' }), { target: { value: 'video' } });
  fireEvent.change(screen.getByLabelText('Video file'), { target: { files: [file] } });
  fireEvent.change(screen.getByRole('spinbutton', { name: 'Sample every (seconds)' }), { target: { value: '2.5' } });
  fireEvent.submit(screen.getByRole('button', { name: 'Create inference job' }).closest('form')!);
  await waitFor(() => expect(createVideoJob).toHaveBeenCalledWith('project', file, 2.5, { demo_mode: false, model_version_id: undefined }));
  fireEvent.change(screen.getByRole('combobox', { name: 'Job source' }), { target: { value: 'camera' } });
  await screen.findByRole('option', { name: 'Desk camera' });
  fireEvent.change(screen.getByRole('combobox', { name: 'Camera stream' }), { target: { value: 'desk' } });
  fireEvent.click(screen.getByRole('button', { name: 'Create inference job' }));
  await waitFor(() => expect(createCameraJob).toHaveBeenCalledWith('project', {
    camera_id: 'desk', frames: 10, demo_mode: false, model_version_id: undefined,
  }));
});
