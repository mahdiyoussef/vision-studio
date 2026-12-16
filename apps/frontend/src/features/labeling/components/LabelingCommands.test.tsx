import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { LabelingCommands } from './LabelingCommands';
import { defaultLabelingShortcuts, labelingChord, readLabelingShortcuts, shortcutConflict } from '../lib/labelingShortcuts';

const modifiers = { ctrlKey: true, altKey: false, metaKey: false, shiftKey: false, isComposing: false };

it('matches Ctrl and Cmd chords while ignoring IME, Alt, and unmodified input', () => {
  expect(labelingChord({ ...modifiers, key: 'K' })).toBe('mod+k');
  expect(labelingChord({ ...modifiers, ctrlKey: false, metaKey: true, shiftKey: true, key: 'Z' })).toBe('mod+shift+z');
  expect(labelingChord({ ...modifiers, key: 'K', isComposing: true })).toBeNull();
  expect(labelingChord({ ...modifiers, key: 'K', altKey: true })).toBeNull();
  expect(labelingChord({ ...modifiers, key: 'K', ctrlKey: false })).toBeNull();
  expect(shortcutConflict(defaultLabelingShortcuts, 'save', 'mod+w')).toBeTruthy();
});

it('searches and runs the first matching available command with Enter', () => {
  const save = vi.fn();
  const next = vi.fn();
  const close = vi.fn();
  render(<LabelingCommands open onOpenChange={close} onCloseFocus={vi.fn()}
    shortcuts={defaultLabelingShortcuts} onShortcutsChange={vi.fn()}
    commands={[
      { id: 'save', label: 'Save annotations', enabled: false, run: save },
      { id: 'saveNext', label: 'Save and next', enabled: true, run: next },
    ]} />);
  const search = screen.getByRole('searchbox', { name: 'Find a command' });
  expect(search).toHaveFocus();
  fireEvent.change(search, { target: { value: 'save' } });
  fireEvent.keyDown(search, { key: 'Enter', isComposing: true });
  expect(next).not.toHaveBeenCalled();
  fireEvent.keyDown(search, { key: 'Enter' });
  expect(save).not.toHaveBeenCalled();
  expect(close).toHaveBeenCalledWith(false);
  expect(next).toHaveBeenCalled();
});

it('reports collisions and persists a valid remapping', async () => {
  window.localStorage.clear();
  const changed = vi.fn();
  render(<LabelingCommands open onOpenChange={vi.fn()} onCloseFocus={vi.fn()}
    shortcuts={defaultLabelingShortcuts} onShortcutsChange={changed} commands={[]} />);
  fireEvent.click(screen.getByRole('button', { name: 'Configure shortcuts' }));
  const save = screen.getByRole('textbox', { name: 'Save annotations' });
  fireEvent.keyDown(save, { key: 'z', ctrlKey: true });
  expect(screen.getByRole('alert')).toHaveTextContent('assigned to Undo');
  expect(save).toHaveValue('Ctrl/Cmd + S');
  fireEvent.keyDown(save, { key: 'g', ctrlKey: true });
  expect(save).toHaveValue('Ctrl/Cmd + G');
  fireEvent.click(screen.getByRole('button', { name: 'Save shortcuts' }));
  await waitFor(() => expect(changed).toHaveBeenCalledWith({ ...defaultLabelingShortcuts, save: 'mod+g' }));
  expect((await readLabelingShortcuts()).save).toBe('mod+g');
  window.localStorage.clear();
});
