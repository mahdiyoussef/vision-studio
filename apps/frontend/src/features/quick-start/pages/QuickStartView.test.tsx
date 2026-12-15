import { fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import type { MediaAsset, Project } from '@vision-studio/shared-types';
import { fetchProjectMedia } from '@/features/media/api/mediaApi';
import { createProject, fetchProjects } from '@/features/projects/api/projectsApi';
import { fetchTrainingRuns, type TrainingRun } from '@/features/training/api/trainingApi';
import { applyImportBatch, previewImport } from '@/features/media/api/datasetImportApi';
import { fetchGeoReferences, saveGeoReference } from '@/features/geoai/api/geoApi';
import { fetchHealth } from '@/services/studioApi';
import { ProjectsView } from '@/features/projects/pages/ProjectsView';
import { QuickStartView } from './QuickStartView';

vi.mock('@/features/media/api/mediaApi', () => ({ fetchProjectMedia: vi.fn() }));
vi.mock('@/features/training/api/trainingApi', () => ({ fetchTrainingRuns: vi.fn() }));
vi.mock('@/features/projects/api/projectsApi', () => ({ createProject: vi.fn(), fetchProjects: vi.fn() }));
vi.mock('@/features/media/api/datasetImportApi', () => ({ applyImportBatch: vi.fn(), previewImport: vi.fn() }));
vi.mock('@/features/geoai/api/geoApi', () => ({ fetchGeoReferences: vi.fn(), saveGeoReference: vi.fn() }));
vi.mock('@/services/studioApi', () => ({ fetchHealth: vi.fn() }));

const project: Project = {
  id: 'project', name: 'My detector', user_id: 'local', task_type: 'detection',
  classes: [], media_count: 0, created_at: '', updated_at: '',
};
const modelRun: TrainingRun = {
  id: 'run', project_id: project.id, name: 'Example', model_variant: 'yolov8n',
  status: 'completed', execution_mode: 'real', metrics_history: [],
  config_yaml: 'epochs: 1', created_at: '', updated_at: '',
};

beforeEach(() => { vi.resetAllMocks(); });

it('opens the guide on the project created through guided setup', async () => {
  vi.mocked(fetchProjects).mockResolvedValue([]);
  vi.mocked(createProject).mockResolvedValue(project);
  const open = vi.fn();
  render(<ProjectsView onStartGuide={open} />);
  fireEvent.click(await screen.findByRole('button', { name: 'Start guided setup' }));
  fireEvent.change(screen.getByRole('textbox', { name: /Project Name/ }), { target: { value: project.name } });
  fireEvent.click(screen.getByRole('button', { name: 'Next' }));
  const detection = screen.getByRole('button', { name: /Object Detection/ });
  fireEvent.click(detection);
  expect(detection).toHaveAttribute('aria-pressed', 'true');
  fireEvent.click(screen.getByRole('button', { name: 'Next' }));
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Create Project' }));
  await screen.findByText(project.name);
  expect(createProject).toHaveBeenCalledWith(expect.objectContaining({
    name: project.name, task_type: 'detection', recipe_id: 'detection',
    classes: [expect.objectContaining({ name: 'Square' }), expect.objectContaining({ name: 'Disk' })],
  }));
  expect(open).toHaveBeenCalledWith(project);
});

it('shows progress from saved media and keeps demo and real training distinct', async () => {
  vi.mocked(fetchProjectMedia).mockResolvedValue([
    { id: 'first', annotations_count: 2 } as MediaAsset, { id: 'second', annotations_count: 0 } as MediaAsset,
  ]);
  vi.mocked(fetchTrainingRuns).mockResolvedValue([
    modelRun, { ...modelRun, id: 'demo', execution_mode: 'demo' },
    { ...modelRun, id: 'failed', status: 'failed' },
  ]);
  const navigate = vi.fn();
  render(<QuickStartView project={project} onNavigate={navigate} />);
  expect(await screen.findByText('Completed runs · 1 real · 1 demo')).toBeInTheDocument();
  expect(screen.getByText('2 imported')).toBeInTheDocument();
  expect(screen.getByText('1 image with saved labels')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Open training' }));
  fireEvent.click(screen.getByRole('button', { name: 'Open inference' }));
  expect(navigate.mock.calls).toEqual([['training'], ['inference']]);
});

it('keeps navigation usable when progress cannot load', async () => {
  vi.mocked(fetchProjectMedia).mockRejectedValue(new Error('Backend unavailable'));
  vi.mocked(fetchTrainingRuns).mockResolvedValue([]);
  const navigate = vi.fn();
  render(<QuickStartView project={project} onNavigate={navigate} />);
  expect(await screen.findByText('Project progress is temporarily unavailable.')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Open image import' }));
  expect(navigate).toHaveBeenCalledWith('labeling');
});

it('reopens a saved recipe and reports actual dataset findings', async () => {
  const saved = { ...project, recipe_id: 'aerial' } as const;
  vi.mocked(fetchProjects).mockResolvedValue([project, saved]);
  const resume = vi.fn();
  const { rerender } = render(<QuickStartView project={null} onNavigate={vi.fn()} onResume={resume} />);
  fireEvent.change(await screen.findByLabelText('Saved recipe project'), { target: { value: saved.id } });
  fireEvent.click(screen.getByRole('button', { name: 'Resume guide' }));
  expect(resume).toHaveBeenCalledWith(saved);
  vi.mocked(fetchProjectMedia).mockResolvedValue([]);
  vi.mocked(fetchTrainingRuns).mockResolvedValue([]);
  vi.mocked(fetchHealth).mockResolvedValue({
    flags: [{ message: 'Unlabeled classes: Building' }], image_count: 1,
    annotation_count: 0, class_distribution: {}, bbox_stats: {}, heatmap: [], imbalance_ratio: 1,
  });
  rerender(<QuickStartView project={saved} onNavigate={vi.fn()} onResume={resume} />);
  fireEvent.click(screen.getByRole('button', { name: 'Check dataset' }));
  expect(await screen.findByText('Unlabeled classes: Building')).toBeVisible();
  expect(screen.getByRole('button', { name: 'Open GeoAI map' })).toBeVisible();
});

it('imports the aerial practice image and places it through the GeoAI API', async () => {
  const saved = { ...project, recipe_id: 'aerial' } as const;
  const base = { id: 'session', created_at: '', receipt: null, skipped_bytes: 0 };
  vi.mocked(fetchProjectMedia).mockResolvedValue([]);
  vi.mocked(fetchTrainingRuns).mockResolvedValue([]);
  vi.mocked(previewImport).mockResolvedValue({
    ...base, remaining: 1, entries: [{ name: 'practice.png', status: 'ready', media_id: 'image' }],
  });
  vi.mocked(applyImportBatch).mockResolvedValue({
    ...base, remaining: 0, entries: [{ name: 'practice.png', status: 'imported', media_id: 'image' }],
  });
  vi.mocked(fetchGeoReferences).mockResolvedValue([]);
  const fetchImage = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(new Blob(['fixture'], { type: 'image/png' })));
  try {
    render(<QuickStartView project={saved} onNavigate={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: 'Add practice image' }));
    expect(await screen.findByText('Practice image added.')).toBeVisible();
    expect(applyImportBatch).toHaveBeenCalledWith(saved.id, 'session');
    expect(saveGeoReference).toHaveBeenCalledWith(saved.id, 'image', expect.objectContaining({ west: -7.641 }));
  } finally {
    fetchImage.mockRestore();
  }
});
