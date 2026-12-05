import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { WorkspaceCommands } from './WorkspaceCommands';

it('searches workspaces and executes a keyboard selection without handling IME composition', () => {
  const onNavigate = vi.fn();
  render(<WorkspaceCommands onClose={vi.fn()} onNavigate={onNavigate} />);
  const search = screen.getByRole('searchbox', { name: 'Find workspace' });
  expect(search).toHaveFocus();
  fireEvent.change(search, { target: { value: 'doctor' } });
  expect(screen.getByRole('button', { name: 'Dataset doctor' })).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Labeling' })).toBeNull();
  fireEvent.keyDown(search, { key: 'Enter', isComposing: true });
  expect(onNavigate).not.toHaveBeenCalled();
  fireEvent.keyDown(search, { key: 'Enter' });
  expect(onNavigate).toHaveBeenCalledWith('dataset-doctor');
  fireEvent.change(search, { target: { value: 'unsupported' } });
  expect(screen.getByText('No matching workspaces.')).toBeVisible();
});
