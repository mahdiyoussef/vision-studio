// SPDX-License-Identifier: MIT

import React, { useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useDispatch, useSelector } from 'react-redux';
import {
    changeFrameAsync, createAnnotationsAsync, fetchAnnotationsAsync, saveAnnotationsAsync, undoActionAsync,
} from 'actions/annotation-actions';
import { Canvas, CanvasMode } from 'cvat-canvas-wrapper';
import { getCore, Job, ObjectState, ObjectType, ShapeType } from 'cvat-core-wrapper';
import { getCVATStore } from 'cvat-store';
import type { CombinedState } from 'reducers';
import isAbleToChangeFrame from 'utils/is-able-to-change-frame';
import type { ThunkDispatch } from 'utils/redux';
import KeyboardAnnotation, { handleButtonKey } from './keyboard-annotation';
import type { ShapeChange, ShapeOption } from './keyboard-annotation';
import type { Draft } from './keyboard-geometry';

function editable(state: ObjectState): boolean {
    return typeof state.clientID === 'number' && Array.isArray(state.points) &&
        state.objectType === ObjectType.SHAPE && !state.lock && !state.hidden && !state.isGroundTruth &&
        (state.shapeType === ShapeType.POLYGON || (state.shapeType === ShapeType.RECTANGLE && !state.rotation));
}

function overlay(canvas: Canvas, draft: Draft): React.ReactNode {
    const content = canvas.html().querySelector('svg#cvat_canvas_content');
    if (!content) return null;
    const { offset, image } = canvas.geometry;
    const x = draft.cursor[0] + offset;
    const y = draft.cursor[1] + offset;
    const translated = draft.vertices.map(([px, py]) => [px + offset, py + offset]);
    let guide: React.ReactNode;
    if (draft.shape === 'rectangle' && translated.length === 2) {
        const [[x1, y1], [x2, y2]] = translated;
        guide = <rect x={Math.min(x1, x2)} y={Math.min(y1, y2)} width={Math.abs(x1 - x2)} height={Math.abs(y1 - y2)} vectorEffect='non-scaling-stroke' />;
    } else if (translated.length > 1) {
        guide = <polyline points={translated.map((point) => point.join(',')).join(' ')} vectorEffect='non-scaling-stroke' />;
    }
    return createPortal(
        <g aria-hidden='true' pointerEvents='none' fill='none' stroke='#39e6c4' strokeWidth='2' strokeDasharray='5 3'>
            {guide}
            <line x1={offset} y1={y} x2={offset + image.width} y2={y} vectorEffect='non-scaling-stroke' />
            <line x1={x} y1={offset} x2={x} y2={offset + image.height} vectorEffect='non-scaling-stroke' />
        </g>,
        content,
    );
}

export default function KeyboardCvatPanel(): React.JSX.Element {
    const [open, setOpen] = useState(false);
    const editorId = useId();
    const focusNext = useRef<number | null>(null);
    const dispatch = useDispatch<ThunkDispatch>();
    const { canvas, player, job, annotations } = useSelector((state: CombinedState) => state.annotation);
    const frame = player.frame.number;
    const instance = canvas.instance;
    const jobInstance = job.instance;
    const ready = open && canvas.ready && instance instanceof Canvas && jobInstance instanceof Job &&
        !player.playing && !player.frame.fetching && !player.frame.data?.deleted &&
        instance.geometry.image.width > 0 && instance.geometry.image.height > 0;

    function currentAnnotation(): CombinedState['annotation'] {
        const current = getCVATStore().getState().annotation;
        if (!ready || current.job.instance !== jobInstance || current.player.frame.number !== frame ||
            !current.canvas.ready || current.canvas.instance !== instance || instance.mode() !== CanvasMode.IDLE ||
            current.player.playing || current.player.frame.fetching || current.player.frame.data?.deleted ||
            current.job.saving) {
            throw new Error('Finish the current canvas operation and open the image before applying changes.');
        }
        return current;
    }

    async function commit(change: ShapeChange): Promise<void> {
        const current = currentAnnotation();
        const label = current.job.labels.find((item) => item.id === change.labelId);
        const shape = change.shape === 'rectangle' ? ShapeType.RECTANGLE : ShapeType.POLYGON;
        if (!label || (label.type && String(label.type) !== 'any' && String(label.type) !== String(shape))) {
            throw new Error('Choose an active label that supports this shape.');
        }
        if (change.id === null) {
            const state = new (getCore().classes.ObjectState)({
                objectType: ObjectType.SHAPE,
                shapeType: shape,
                frame,
                points: change.points,
                label,
                zOrder: current.annotations.zLayer.cur,
            });
            const ids = await dispatch(createAnnotationsAsync([state]));
            if (!ids.length) throw new Error('CVAT could not create the annotation.');
            return;
        }

        const existing = current.annotations.states.find((state) => state.clientID === change.id);
        if (!existing || !editable(existing) || existing.frame !== frame || existing.shapeType !== shape) {
            throw new Error('This annotation is no longer editable on the current frame.');
        }
        const previous = { label: existing.label, points: existing.points };
        existing.label = label;
        existing.points = change.points;
        try {
            await existing.save();
        } catch (error) {
            existing.label = previous.label;
            if (previous.points) existing.points = previous.points;
            throw error;
        }
        await dispatch(fetchAnnotationsAsync());
    }

    async function undo(): Promise<void> {
        const { history } = currentAnnotation().annotations;
        if (!history.undo.length) throw new Error('There is no annotation action to undo.');
        await dispatch(undoActionAsync());
        if (getCVATStore().getState().annotation.annotations.history.undo.length >= history.undo.length) {
            throw new Error('CVAT could not undo the last annotation action.');
        }
    }

    async function save(): Promise<void> {
        currentAnnotation();
        await dispatch(saveAnnotationsAsync());
    }

    async function next(): Promise<void> {
        currentAnnotation();
        if (!(jobInstance instanceof Job) || frame >= jobInstance.stopFrame) {
            throw new Error('This is the last frame in the job.');
        }
        const target = await jobInstance.frames.search({ notDeleted: true }, frame + 1, jobInstance.stopFrame);
        if (target === null) throw new Error('There is no next image in this job.');
        currentAnnotation();
        if (!isAbleToChangeFrame(target)) throw new Error('CVAT is still processing the current frame.');
        focusNext.current = target;
        await dispatch(changeFrameAsync(target));
        if (getCVATStore().getState().annotation.player.frame.number !== target) {
            focusNext.current = null;
            throw new Error('CVAT could not open the next image.');
        }
    }

    const shapes: ShapeOption[] = annotations.states.filter(editable).map((state) => ({
        id: state.clientID as number,
        labelId: state.label.id,
        shape: state.shapeType === ShapeType.RECTANGLE ? 'rectangle' : 'polygon',
        points: state.points as number[],
    }));

    return (
        <div
            style={{ flex: '0 0 auto', width: open ? 'min(320px, 35vw)' : 'auto', overflowY: 'auto', padding: '0.5rem' }}
        >
            <button
                type='button'
                aria-expanded={open}
                aria-controls={editorId}
                onClick={() => setOpen((value) => !value)}
                onKeyDownCapture={handleButtonKey}
                onKeyUpCapture={handleButtonKey}
            >
                Keyboard drawing
            </button>
            <div id={editorId} hidden={!open}>
                {ready ? (
                    <KeyboardAnnotation
                        key={`${jobInstance.id}:${frame}`}
                        bounds={instance.geometry.image}
                        labels={job.labels}
                        shapes={shapes}
                        commit={commit}
                        undo={undo}
                        save={save}
                        next={next}
                        focusCrosshair={focusNext.current === frame}
                        overlay={(draft) => overlay(instance, draft)}
                    />
                ) : open && <p role='status'>Open an editable image in CVAT’s standard 2D workspace.</p>}
            </div>
        </div>
    );
}
