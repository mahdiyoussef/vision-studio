import React from 'react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import KeyboardCvatPanel from './keyboard-cvat-panel';
import type { KeyboardAnnotationProps } from './keyboard-annotation';
import * as fixture from './tests/cvat-fixture';

const child = vi.hoisted(() => ({ props: null as KeyboardAnnotationProps | null }));
vi.mock('./keyboard-annotation', async (importOriginal) => ({
    ...await importOriginal<typeof import('./keyboard-annotation')>(),
    default: (props: KeyboardAnnotationProps) => {
        child.props = props;
        return <div>Editor ready{props.overlay?.({
            shape: 'rectangle', cursor: [10, 20], vertices: [[1, 2], [30, 40]], selected: null,
        })}</div>;
    },
}));
beforeEach(() => { vi.clearAllMocks(); fixture.reset(); child.props = null; });
afterEach(cleanup);

function open() {
    const view = render(<KeyboardCvatPanel />);
    fireEvent.click(screen.getByRole('button', { name: 'Keyboard drawing' }));
    expect(screen.getByText('Editor ready')).toBeTruthy();
    return { ...view, editor: child.props! };
}

it('opens on Enter and Space without dispatching those keys to the CVAT workspace', () => {
    const onKeyDown = vi.fn();
    render(<div onKeyDown={onKeyDown}><KeyboardCvatPanel /></div>);
    const disclosure = screen.getByRole('button', { name: 'Keyboard drawing' });
    expect(disclosure.getAttribute('aria-expanded')).toBe('false');
    expect(fireEvent.keyDown(disclosure, { key: 'Enter' })).toBe(false);
    expect(disclosure.getAttribute('aria-expanded')).toBe('true');
    fireEvent.keyDown(disclosure, { key: 'Enter', repeat: true });
    expect(disclosure.getAttribute('aria-expanded')).toBe('true');
    expect(fireEvent.keyDown(disclosure, { key: ' ' })).toBe(false);
    expect(disclosure.getAttribute('aria-expanded')).toBe('false');
    expect(onKeyDown).not.toHaveBeenCalled();
});
const box = { id: null, labelId: 1, shape: 'rectangle' as const, points: [10, 10, 30, 40] };

it('creates with CVAT ObjectState and reports swallowed create failures', async () => {
    const { editor } = open();
    await editor.commit(box);
    const created = fixture.createAnnotationsAsync.mock.calls[0][0][0];
    expect(created).toBeInstanceOf(fixture.ObjectState);
    expect(created).toMatchObject({ objectType: 'shape', frame: 0, points: box.points, zOrder: 2, label: { id: 1 } });
    fixture.createAnnotationsAsync.mockReturnValueOnce(async () => []);
    await expect(editor.commit(box)).rejects.toThrow('could not create');
});

it('edits an existing shape and restores its values if the core save fails', async () => {
    const existing = new fixture.ObjectState({ clientID: 5, points: [1, 2, 20, 30] });
    fixture.store.annotation.annotations.states = [existing];
    const { editor } = open();
    await editor.commit({ ...box, id: 5 });
    expect(existing.save).toHaveBeenCalledTimes(1);
    expect(fixture.fetchAnnotationsAsync).toHaveBeenCalledTimes(1);
    const previous = existing.points;
    existing.save.mockRejectedValueOnce(new Error('Read only'));
    await expect(editor.commit({ ...box, id: 5, points: [2, 3, 4, 5] })).rejects.toThrow('Read only');
    expect(existing.points).toEqual(previous);
});

it('excludes locked, rotated, hidden, track and ground truth shapes and rejects stale edits', async () => {
    fixture.store.annotation.annotations.states = [
        new fixture.ObjectState({ clientID: 1 }),
        new fixture.ObjectState({ clientID: 2, lock: true }),
        new fixture.ObjectState({ clientID: 3, rotation: 45 }),
        new fixture.ObjectState({ clientID: 4, hidden: true }),
        new fixture.ObjectState({ clientID: 5, objectType: fixture.ObjectType.TRACK }),
        new fixture.ObjectState({ clientID: 6, isGroundTruth: true }),
    ];
    const { editor } = open();
    expect(editor.shapes.map(({ id }) => id)).toEqual([1]);
    fixture.store.annotation.annotations.states[0].lock = true;
    await expect(editor.commit({ ...box, id: 1 })).rejects.toThrow('no longer editable');
    fixture.store.annotation.player.frame.number = 2;
    await expect(editor.commit(box)).rejects.toThrow('current canvas operation');
    expect(fixture.createAnnotationsAsync).not.toHaveBeenCalled();
});

it('guards active drawing, invalid labels, empty undo and failed CVAT undo', async () => {
    const { editor } = open();
    const canvas = fixture.store.annotation.canvas.instance!;
    canvas.mode.mockReturnValueOnce(fixture.CanvasMode.DRAW);
    await expect(editor.commit(box)).rejects.toThrow('current canvas operation');
    await expect(editor.commit({ ...box, labelId: 999 })).rejects.toThrow('active label');
    fixture.undoActionAsync.mockReturnValueOnce(async () => {});
    await expect(editor.undo()).rejects.toThrow('could not undo');
    await editor.undo();
    await expect(editor.undo()).rejects.toThrow('no annotation action');
});

it('propagates save failures, skips deleted frames and verifies navigation before restoring focus', async () => {
    const { editor, rerender } = open();
    fixture.saveAnnotationsAsync.mockReturnValueOnce(async () => { throw new Error('Offline'); });
    await expect(editor.save()).rejects.toThrow('Offline');
    const job = fixture.store.annotation.job.instance!;
    job.frames.search.mockResolvedValueOnce(3);
    await editor.next();
    expect(job.frames.search).toHaveBeenCalledWith({ notDeleted: true }, 1, 10);
    expect(fixture.changeFrameAsync).toHaveBeenCalledWith(3);
    rerender(<KeyboardCvatPanel />);
    expect(child.props!.focusCrosshair).toBe(true);
    fixture.changeFrameAsync.mockReturnValueOnce(async () => {});
    await expect(child.props!.next()).rejects.toThrow('could not open');
    job.frames.search.mockResolvedValueOnce(null);
    await expect(child.props!.next()).rejects.toThrow('no next image');
});

it('draws the draft on CVAT’s SVG using the same image offset as upstream shapes', () => {
    const canvas = fixture.store.annotation.canvas.instance!;
    canvas.root.innerHTML = '<svg id="cvat_canvas_content"></svg>';
    document.body.append(canvas.root);
    const { unmount } = open();
    const rectangle = canvas.root.querySelector('rect')!;
    expect(rectangle.getAttribute('x')).toBe('1001');
    expect(rectangle.getAttribute('y')).toBe('1002');
    expect(rectangle.getAttribute('width')).toBe('29');
    expect(canvas.root.querySelector('g')!.getAttribute('pointer-events')).toBe('none');
    unmount();
    expect(canvas.root.querySelector('g')).toBeNull();
    canvas.root.remove();
});
