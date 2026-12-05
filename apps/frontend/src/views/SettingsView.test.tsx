import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import type { Project } from '@vision-studio/shared-types';
import { SettingsView } from './SettingsView';
import { desktopBridge, fetchRuntimeDiagnostics, readTrainingDevice, writeTrainingDevice } from '@/api/desktopSettings';
import { getProject, previewClassRetirement, retireProjectClass } from '@/api/projectsApi';

vi.mock('@/api/desktopSettings', () => ({
  desktopBridge: vi.fn(), fetchRuntimeDiagnostics: vi.fn(), readTrainingDevice: vi.fn(), writeTrainingDevice: vi.fn(),
}));
vi.mock('@/api/projectsApi', () => ({
  getProject: vi.fn(), previewClassRetirement: vi.fn(), retireProjectClass: vi.fn(),
  renameProjectClass: vi.fn(), updateProject: vi.fn(),
}));

const project: Project = {
  id: 'project', user_id: 'local', name: 'Workspace', task_type: 'detection', media_count: 1,
  created_at: '', updated_at: '',
  classes: [
    { id: 'source', project_id: 'project', name: 'Source', color: '#fff' },
    { id: 'target', project_id: 'project', name: 'Target', color: '#ccc' },
  ],
};

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(readTrainingDevice).mockResolvedValue('auto');
  vi.mocked(fetchRuntimeDiagnostics).mockResolvedValue({
    python_version: '3.12', os: 'Linux', architecture: 'x86_64', packages: { torch: null }, cuda_devices: [],
    accelerator_error: null, data_directory: '/local', free_bytes: 1024 ** 3,
  });
});

it('loads diagnostics and saves the default device', async () => {
  const change = vi.fn();
  render(<SettingsView project={null} onProjectChange={vi.fn()} onTrainingDeviceChange={change} />);
  expect(await screen.findByText('3.12 · Linux x86_64')).toBeInTheDocument();
  fireEvent.change(screen.getByRole('combobox', { name: 'Default training device' }), { target: { value: 'cpu' } });
  fireEvent.click(screen.getByRole('button', { name: 'Save device preference' }));
  expect(await screen.findByText('Training device saved.')).toBeVisible();
  expect(change).toHaveBeenCalledWith('cpu');
  expect(writeTrainingDevice).toHaveBeenCalledWith('cpu');
});

it('loads and updates the desktop export folder', async () => {
  const bridge = {
    readExportDirectory: vi.fn().mockResolvedValue('/old'), chooseExportDirectory: vi.fn().mockResolvedValue('/new'),
    resetExportDirectory: vi.fn(), readCvatLink: vi.fn(), writeCvatLink: vi.fn(), openCvatJob: vi.fn(), readTrainingDevice: vi.fn(), writeTrainingDevice: vi.fn(), openWorkspaceData: vi.fn(),
  };
  vi.mocked(desktopBridge).mockReturnValue(bridge);
  render(<SettingsView project={null} onProjectChange={vi.fn()} onTrainingDeviceChange={vi.fn()} />);
  await screen.findByText('/old');
  fireEvent.click(screen.getByRole('button', { name: 'Choose export folder' }));
  expect(await screen.findByText('/new')).toBeVisible();
  fireEvent.click(screen.getByRole('button', { name: 'Use system default' }));
  expect(await screen.findByText('System default')).toBeVisible();
});

it('requires a current impact preview before merging a label', async () => {
  const updated = { ...project, classes: project.classes.slice(1) };
  const plan = {
    source_id: 'source', source_name: 'Source', destination_id: 'target', destination_name: 'Target',
    revision: 'confirmed-revision', annotation_count: 4, image_count: 2,
  };
  vi.mocked(previewClassRetirement).mockResolvedValue(plan);
  vi.mocked(retireProjectClass).mockResolvedValue(plan);
  vi.mocked(getProject).mockResolvedValue(updated);
  const change = vi.fn();
  render(<SettingsView project={project} onProjectChange={change} onTrainingDeviceChange={vi.fn()} />);
  expect(screen.queryByRole('button', { name: 'Confirm merge' })).toBeNull();
  fireEvent.change(screen.getByRole('combobox', { name: 'Replacement label' }), { target: { value: 'target' } });
  fireEvent.click(screen.getByRole('button', { name: 'Preview impact' }));
  expect(await screen.findByText('Move 4 annotations across 2 images from Source to Target.')).toBeVisible();
  expect(retireProjectClass).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'Confirm merge' }));
  await waitFor(() => expect(retireProjectClass).toHaveBeenCalledWith(project.id, plan));
  expect(change).toHaveBeenCalledWith(updated);
});
