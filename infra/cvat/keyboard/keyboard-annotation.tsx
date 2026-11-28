// SPDX-License-Identifier: MIT

import React, { useEffect, useRef, useState } from 'react';
import type { KeyboardEvent } from 'react';
import { aim, finish, newDraft, place, removeLast, selectVertex } from './keyboard-geometry';
import type { Bounds, Draft, Shape } from './keyboard-geometry';

export type LabelOption = { id: number; name: string; type?: string };
export type ShapeOption = { id: number; labelId: number; shape: Shape; points: number[] };
export type ShapeChange = { id: number | null; labelId: number; shape: Shape; points: number[] };
export type KeyboardAnnotationProps = {
    bounds: Bounds;
    labels: LabelOption[];
    shapes: ShapeOption[];
    commit: (change: ShapeChange) => Promise<void>;
    save: () => Promise<void>;
    undo: () => Promise<void>;
    next: () => Promise<void>;
    focusCrosshair?: boolean;
    overlay?: (draft: Draft) => React.ReactNode;
};

const moves: Record<string, [number, number]> = {
    ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1],
};

function supports(label: LabelOption, shape: Shape): boolean {
    return !label.type || label.type === 'any' || label.type === shape;
}

export function handleButtonKey(event: KeyboardEvent<HTMLElement>): void {
    const target = event.target;
    if (!(target instanceof HTMLButtonElement) || target.matches(':disabled') ||
        (event.key !== 'Enter' && event.key !== ' ') || event.altKey || event.ctrlKey ||
        event.metaKey || event.shiftKey || event.nativeEvent.isComposing) return;
    // CVAT handles these keys globally, so activate panel buttons before the event reaches its shortcuts.
    event.preventDefault();
    event.stopPropagation();
    if (event.type === 'keydown' && !event.repeat) target.click();
}

export default function KeyboardAnnotation(props: KeyboardAnnotationProps): React.JSX.Element {
    const { bounds, shapes, labels } = props;
    const [draft, setDraft] = useState(() => newDraft('rectangle', bounds));
    const [editingId, setEditingId] = useState<number | null>(null);
    const [labelId, setLabelId] = useState<number | null>(null);
    const [coordinateFields, setCoordinateFields] = useState(() => draft.cursor.map(String));
    const [message, setMessage] = useState('');
    const [busy, setBusy] = useState(false);
    const lock = useRef(false);
    const section = useRef<HTMLElement>(null);
    const restoreFocus = useRef<HTMLElement | null>(null);
    const cursorRegion = useRef<HTMLDivElement>(null);
    useEffect(() => {
        if (props.focusCrosshair) cursorRegion.current?.focus();
    }, [props.focusCrosshair]);
    useEffect(() => {
        if (!busy && restoreFocus.current) {
            const target = restoreFocus.current;
            restoreFocus.current = null;
            if (target.isConnected && section.current?.contains(target) &&
                (document.activeElement === document.body || document.activeElement === target)) target.focus();
        }
    }, [busy]);
    const allowed = labels.filter((label) => supports(label, draft.shape));
    const activeLabel = allowed.find((label) => label.id === labelId) ?? allowed[0];

    function update(next: Draft): void {
        setDraft(next);
        setCoordinateFields(next.cursor.map(String));
        setMessage('');
    }

    function reset(shape: Shape): void {
        setEditingId(null);
        update(newDraft(shape, bounds));
    }

    function selectShape(id: number | null): void {
        const existing = shapes.find((shape) => shape.id === id);
        if (!existing) {
            reset(draft.shape);
            return;
        }
        try {
            update(newDraft(existing.shape, bounds, existing.points));
            setEditingId(existing.id);
            setLabelId(existing.labelId);
        } catch (error) {
            setMessage(String(error instanceof Error ? error.message : error));
        }
    }

    function addPoint(target: Draft): void {
        try {
            update(place(target));
        } catch (error) {
            setMessage(String(error instanceof Error ? error.message : error));
        }
    }

    function addFromFields(): void {
        try {
            if (coordinateFields.some((value) => !value.trim())) throw new Error('Enter both coordinates.');
            addPoint(aim(draft, [Number(coordinateFields[0]), Number(coordinateFields[1])], bounds));
        } catch (error) {
            setMessage(String(error instanceof Error ? error.message : error));
        }
    }

    function onCursorKey(event: KeyboardEvent<HTMLDivElement>): void {
        if (event.target !== event.currentTarget || event.nativeEvent.isComposing ||
            event.ctrlKey || event.metaKey || event.altKey) return;
        const direction = moves[event.key];
        if (!direction && !['Enter', 'Backspace', 'Escape'].includes(event.key)) return;
        event.preventDefault();
        event.stopPropagation();
        if (lock.current || (!direction && event.repeat)) return;
        if (direction) {
            const step = event.shiftKey ? 10 : 1;
            update(aim(draft, [
                draft.cursor[0] + (direction[0] * step),
                draft.cursor[1] + (direction[1] * step),
            ], bounds));
        } else if (event.key === 'Enter') {
            addPoint(draft);
        } else if (event.key === 'Backspace') {
            update(removeLast(draft));
        } else {
            reset(draft.shape);
            setMessage('Draft discarded.');
        }
    }

    async function run(operation: () => Promise<void>, done: string): Promise<void> {
        if (lock.current) return;
        lock.current = true;
        const focused = document.activeElement;
        restoreFocus.current = focused instanceof HTMLElement && section.current?.contains(focused) ? focused : null;
        setBusy(true);
        setMessage('');
        try {
            await operation();
            setMessage(done);
        } catch (error) {
            setMessage(String(error instanceof Error ? error.message : error));
        } finally {
            lock.current = false;
            setBusy(false);
        }
    }

    function apply(): void {
        void run(async () => {
            if (!activeLabel) throw new Error('Choose a compatible label.');
            const points = finish(draft);
            await props.commit({ id: editingId, labelId: activeLabel.id, shape: draft.shape, points });
            reset(draft.shape);
        }, 'Annotation applied. Save the frame to persist it.');
    }

    const points = draft.vertices.map((point) => point.join(',')).join(' ');
    const hasDraft = editingId !== null || draft.vertices.length > 0;

    return (
        <section
            ref={section}
            aria-label='Keyboard annotation'
            onKeyDownCapture={handleButtonKey}
            onKeyUpCapture={handleButtonKey}
        >
            <p>Use Tab to reach the crosshair. Arrows move one pixel. Hold Shift to move ten.
                Enter places or updates a point. Backspace removes the last point. Escape discards the draft.</p>
            <p>Apply or discard the draft before saving, undoing an annotation, or going to the next frame.</p>
            <fieldset disabled={busy}>
                <legend>Box and polygon coordinates</legend>
                <label>
                    Existing shape
                    <select value={editingId ?? ''} onChange={(event) => {
                        selectShape(event.target.value ? Number(event.target.value) : null);
                    }}>
                        <option value=''>New shape</option>
                        {shapes.map((shape) => <option key={shape.id} value={shape.id}>
                            {shape.shape === 'rectangle' ? 'Box' : 'Polygon'} {shape.id}
                        </option>)}
                    </select>
                </label>
                <label>
                    Shape
                    <select value={draft.shape} disabled={editingId !== null} onChange={(event) => {
                        reset(event.target.value as Shape);
                    }}>
                        <option value='rectangle'>Box</option>
                        <option value='polygon'>Polygon</option>
                    </select>
                </label>
                <label>
                    Label
                    <select value={activeLabel?.id ?? ''} onChange={(event) => setLabelId(Number(event.target.value))}>
                        {allowed.length === 0 && <option value=''>No compatible labels</option>}
                        {allowed.map((label) => <option key={label.id} value={label.id}>{label.name}</option>)}
                    </select>
                </label>
                <div
                    ref={cursorRegion}
                    role='group'
                    aria-label='Image crosshair'
                    tabIndex={busy ? -1 : 0}
                    aria-disabled={busy}
                    onKeyDown={onCursorKey}
                >
                    <span aria-live='polite'>Crosshair X {draft.cursor[0]}, Y {draft.cursor[1]}</span>
                    <svg aria-hidden='true' viewBox={`0 0 ${bounds.width} ${bounds.height}`} width='100%' height='120'>
                        <rect width={bounds.width} height={bounds.height} fill='#172634' />
                        <polyline points={points} fill='none' stroke='#79e2ca' vectorEffect='non-scaling-stroke' />
                        <line x1='0' y1={draft.cursor[1]} x2={bounds.width} y2={draft.cursor[1]} stroke='white' vectorEffect='non-scaling-stroke' />
                        <line x1={draft.cursor[0]} y1='0' x2={draft.cursor[0]} y2={bounds.height} stroke='white' vectorEffect='non-scaling-stroke' />
                    </svg>
                </div>
                <label>
                    Point to edit
                    <select value={draft.selected ?? ''} onChange={(event) => {
                        update(event.target.value ? selectVertex(draft, Number(event.target.value)) : { ...draft, selected: null });
                    }}>
                        <option value=''>Add a point</option>
                        {draft.vertices.map(([x, y], index) => <option key={index} value={index}>
                            {index + 1}. X {x}, Y {y}
                        </option>)}
                    </select>
                </label>
                {['X', 'Y'].map((axis, index) => (
                    <label key={axis}>
                        {axis} coordinate
                        <input type='number' step='any' value={coordinateFields[index]} onChange={(event) => {
                            const value = event.target.value;
                            setCoordinateFields((previous) => previous.map((entry, i) => (i === index ? value : entry)));
                        }} />
                    </label>
                ))}
                <div>
                    <button type='button' onClick={addFromFields}>{draft.selected === null ? 'Place point' : 'Update point'}</button>
                    <button type='button' onClick={() => update(removeLast(draft))}>Remove last point</button>
                    <button type='button' onClick={apply}>Apply annotation</button>
                    <button type='button' onClick={() => reset(draft.shape)}>Discard draft</button>
                </div>
                <div>
                    <button type='button' disabled={hasDraft} onClick={() => void run(props.undo, 'Last annotation action undone.')}>Undo annotation</button>
                    <button type='button' disabled={hasDraft} onClick={() => void run(props.save, 'Frame saved.')}>Save frame</button>
                    <button type='button' disabled={hasDraft} onClick={() => void run(async () => {
                        await props.save();
                        await props.next();
                    }, 'Frame saved.')}>Save and go to next frame</button>
                </div>
            </fieldset>
            <p role='status'>{message}</p>
            {props.overlay?.(draft)}
        </section>
    );
}
