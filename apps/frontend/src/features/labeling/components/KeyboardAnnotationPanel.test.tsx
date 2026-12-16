import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { KeyboardAnnotationPanel } from './KeyboardAnnotationPanel';
import type { CanvasAnnotation } from '../lib/annotationGeometry';

function renderPanel(annotations: CanvasAnnotation[] = []) {
  const onChange = vi.fn();
  const onDraftChange = vi.fn();
  render(<KeyboardAnnotationPanel bounds={{ width: 15, height: 20 }} annotations={annotations}
    classes={[{ id: 'label', project_id: 'project', name: 'Object', color: '#ffffff' }]}
    activeClassId="label" onChange={onChange} onOverlay={vi.fn()} onDraftChange={onDraftChange} />);
  const crosshair = screen.getByRole('group', { name: 'Image crosshair' });
  return { onChange, onDraftChange, crosshair };
}

it('creates a clamped box with the crosshair and ignores IME and modifier keys', () => {
  const { onChange, crosshair } = renderPanel();
  expect(crosshair).toHaveFocus();
  fireEvent.keyDown(crosshair, { key: 'Enter', isComposing: true });
  expect(screen.getByRole('status')).toHaveTextContent('0 points');
  fireEvent.keyDown(crosshair, { key: 'Enter' });
  fireEvent.keyDown(crosshair, { key: 'ArrowRight', shiftKey: true });
  fireEvent.keyDown(crosshair, { key: 'ArrowRight', shiftKey: true });
  fireEvent.keyDown(crosshair, { key: 'ArrowDown', shiftKey: true });
  fireEvent.keyDown(crosshair, { key: 'ArrowDown', ctrlKey: true });
  fireEvent.keyDown(crosshair, { key: 'Enter' });
  fireEvent.click(screen.getByRole('button', { name: 'Apply shape' }));
  expect(onChange).toHaveBeenCalledWith([expect.objectContaining({
    project_class_id: 'label', annotation_type: 'box', bbox: { x: 0, y: 0, w: 15, h: 10 }, area: 150,
  })]);
  expect(crosshair).toHaveFocus();
});

it('moves a selected polygon vertex without changing ID or origin', () => {
  const polygon: CanvasAnnotation = {
    id: 'polygon', annotation_type: 'polygon', project_class_id: 'label', is_model_generated: true,
    coordinates: { points: [[0, 0], [10, 0], [0, 10]] }, bbox: { x: 0, y: 0, w: 10, h: 10 }, area: 50,
  };
  const { onChange, onDraftChange } = renderPanel([polygon]);
  fireEvent.change(screen.getByRole('combobox', { name: 'Annotation' }), { target: { value: 'polygon' } });
  fireEvent.change(screen.getByRole('combobox', { name: 'Point to edit' }), { target: { value: '1' } });
  fireEvent.change(screen.getByRole('spinbutton', { name: 'X coordinate' }), { target: { value: '12' } });
  fireEvent.click(screen.getByRole('button', { name: 'Move point' }));
  expect(onDraftChange).toHaveBeenLastCalledWith(true);
  fireEvent.click(screen.getByRole('button', { name: 'Apply shape' }));
  expect(onChange).toHaveBeenCalledWith([expect.objectContaining({
    id: 'polygon', is_model_generated: true, coordinates: { points: [[0, 0], [12, 0], [0, 10]] }, area: 60,
  })]);
});

it('can reset in-progress geometry without applying or deleting a saved annotation', () => {
  const { onChange, onDraftChange, crosshair } = renderPanel();
  fireEvent.keyDown(crosshair, { key: 'Enter' });
  expect(screen.getByRole('button', { name: 'Apply shape' })).toBeDisabled();
  fireEvent.keyDown(crosshair, { key: 'Escape' });
  expect(onDraftChange).toHaveBeenLastCalledWith(false);
  expect(screen.getByRole('status')).toHaveTextContent('0 points');
  expect(onChange).not.toHaveBeenCalled();
});
