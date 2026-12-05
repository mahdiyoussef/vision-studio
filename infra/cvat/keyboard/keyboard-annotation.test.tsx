import React from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import KeyboardAnnotation from './keyboard-annotation';
import type { KeyboardAnnotationProps } from './keyboard-annotation';

afterEach(cleanup);

function setup(overrides: Partial<KeyboardAnnotationProps> = {}) {
    const props: KeyboardAnnotationProps = {
        bounds: { width: 100, height: 80 }, labels: [{ id: 1, name: 'Animal', type: 'any' }],
        shapes: [], commit: vi.fn().mockResolvedValue(undefined), save: vi.fn().mockResolvedValue(undefined),
        undo: vi.fn().mockResolvedValue(undefined), next: vi.fn().mockResolvedValue(undefined), ...overrides,
    };
    render(<KeyboardAnnotation {...props} />);
    return props;
}

const button = (name: string) => screen.getByRole('button', { name });
const crosshair = () => screen.getByRole('group', { name: 'Image crosshair' });
function point(x: string, y: string) {
    fireEvent.change(screen.getByLabelText('X coordinate'), { target: { value: x } });
    fireEvent.change(screen.getByLabelText('Y coordinate'), { target: { value: y } });
    fireEvent.click(button('Place point'));
}

describe('keyboard geometry editor', () => {
    it('places and labels a box with scoped arrow and Enter keys', async () => {
        const props = setup({ focusCrosshair: true });
        expect(document.activeElement).toBe(crosshair());
        fireEvent.keyDown(crosshair(), { key: 'Enter' });
        expect((button('Save frame') as HTMLButtonElement).disabled).toBe(true);
        fireEvent.keyDown(crosshair(), { key: 'ArrowRight', shiftKey: true });
        fireEvent.keyDown(crosshair(), { key: 'ArrowDown' });
        fireEvent.keyDown(crosshair(), { key: 'Enter' });
        expect(fireEvent.keyDown(button('Apply annotation'), { key: 'Enter' })).toBe(false);
        await waitFor(() => expect(props.commit).toHaveBeenCalledWith({
            id: null, labelId: 1, shape: 'rectangle', points: [50, 40, 60, 41],
        }));
        await screen.findByText('Annotation applied. Save the frame to persist it.');
        expect(fireEvent.keyDown(button('Save frame'), { key: ' ' })).toBe(false);
        await screen.findByText('Frame saved.');
        expect(props.save).toHaveBeenCalledTimes(1);
    });

    it('edits polygon vertex zero with subpixel coordinates and preserves its ID and label', async () => {
        const props = setup({
            labels: [{ id: 1, name: 'Box only', type: 'rectangle' }, { id: 2, name: 'Leaf', type: 'polygon' }],
            shapes: [{ id: 7, labelId: 2, shape: 'polygon', points: [1, 2, 20, 2, 10, 30] }],
        });
        fireEvent.change(screen.getByLabelText('Existing shape'), { target: { value: '7' } });
        expect((screen.getByLabelText('Label') as HTMLSelectElement).value).toBe('2');
        fireEvent.change(screen.getByLabelText('Point to edit'), { target: { value: '' } });
        fireEvent.change(screen.getByLabelText('Point to edit'), { target: { value: '0' } });
        fireEvent.change(screen.getByLabelText('X coordinate'), { target: { value: '1.25' } });
        fireEvent.click(button('Update point'));
        fireEvent.click(button('Apply annotation'));
        await waitFor(() => expect(props.commit).toHaveBeenCalledWith({
            id: 7, labelId: 2, shape: 'polygon', points: [1.25, 2, 20, 2, 10, 30],
        }));
    });

    it('leaves native text entry, modifiers, composition and repeat Enter alone', () => {
        setup();
        fireEvent.keyDown(screen.getByLabelText('X coordinate'), { key: 'ArrowRight' });
        fireEvent.keyDown(crosshair(), { key: 'ArrowRight', ctrlKey: true });
        fireEvent.keyDown(crosshair(), { key: 'ArrowRight', isComposing: true });
        fireEvent.keyDown(crosshair(), { key: 'Enter', repeat: true });
        expect(screen.getByText('Crosshair X 50, Y 40')).toBeTruthy();
        expect(screen.getByLabelText('Point to edit').children).toHaveLength(1);
        fireEvent.keyDown(crosshair(), { key: 'Enter' });
        fireEvent.keyDown(crosshair(), { key: 'Backspace' });
        expect(screen.getByLabelText('Point to edit').children).toHaveLength(1);
        fireEvent.keyDown(crosshair(), { key: 'Escape' });
        expect(screen.getByRole('status').textContent).toBe('Draft discarded.');
    });

    it('validates missing coordinates, incomplete boxes and incompatible labels', async () => {
        const props = setup({ labels: [{ id: 1, name: 'Polygon only', type: 'polygon' }] });
        fireEvent.change(screen.getByLabelText('X coordinate'), { target: { value: '' } });
        fireEvent.click(button('Place point'));
        expect(screen.getByRole('status').textContent).toBe('Enter both coordinates.');
        fireEvent.click(button('Apply annotation'));
        await screen.findByText('Choose a compatible label.');
        expect(props.commit).not.toHaveBeenCalled();
        fireEvent.change(screen.getByLabelText('Shape'), { target: { value: 'polygon' } });
        fireEvent.click(button('Apply annotation'));
        await screen.findByText('Place at least three vertices to finish the polygon.');
    });

    it('retains a failed commit and suppresses duplicate asynchronous operations', async () => {
        let fail!: (reason: Error) => void;
        const props = setup({ commit: vi.fn(() => new Promise<void>((_, reject) => { fail = reject; })) });
        point('10', '10'); point('30', '40');
        button('Apply annotation').focus();
        fireEvent.click(button('Apply annotation'));
        fireEvent.click(button('Apply annotation'));
        fireEvent.keyDown(crosshair(), { key: 'Escape' });
        expect(props.commit).toHaveBeenCalledTimes(1);
        fail(new Error('Server rejected the annotation.'));
        await screen.findByText('Server rejected the annotation.');
        expect(document.activeElement).toBe(button('Apply annotation'));
        expect(screen.getByLabelText('Point to edit').children).toHaveLength(3);
        expect((button('Save and go to next frame') as HTMLButtonElement).disabled).toBe(true);
    });

    it('saves before advancing and stays on the frame when persistence fails', async () => {
        const order: string[] = [];
        const props = setup({ save: vi.fn(async () => { order.push('save'); }), next: vi.fn(async () => { order.push('next'); }) });
        fireEvent.click(button('Save and go to next frame'));
        await screen.findByText('Frame saved.');
        expect(order).toEqual(['save', 'next']);
        vi.mocked(props.save).mockRejectedValueOnce(new Error('Connection lost.'));
        fireEvent.click(button('Save and go to next frame'));
        await screen.findByText('Connection lost.');
        expect(props.next).toHaveBeenCalledTimes(1);
        fireEvent.click(button('Undo annotation'));
        await screen.findByText('Last annotation action undone.');
        expect(props.undo).toHaveBeenCalledTimes(1);
    });
});
