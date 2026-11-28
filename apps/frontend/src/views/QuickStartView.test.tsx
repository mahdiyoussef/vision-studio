import { fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import type { MediaAsset, Project } from '@vision-studio/shared-types';
import { fetchProjectMedia } from '@/api/mediaApi';
import { createProject, fetchProjects } from '@/api/projectsApi';
import { fetchTrainingRuns, type TrainingRun } from '@/api/trainingApi';
import { ProjectsView } from './ProjectsView';
import { QuickStartView } from './QuickStartView';

vi.mock('@/api/mediaApi', () => ({ fetchProjectMedia: vi.fn() }));
vi.mock('@/api/trainingApi', () => ({ fetchTrainingRuns: vi.fn() }));
vi.mock('@/api/projectsApi', () => ({ createProject: vi.fn(), fetchProjects: vi.fn() }));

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
  expect(createProject).toHaveBeenCalledWith(expect.objectContaining({ name: project.name, task_type: 'detection' }));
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
