import assert from 'node:assert/strict';
import test from 'node:test';

import { aim, clampPoint, finish, newDraft, place, removeLast, selectVertex } from './keyboard-geometry.ts';

const bounds = { width: 120, height: 80 };
const add = (draft, x, y) => place(aim(draft, [x, y], bounds));

test('moves within the frame and normalizes reversed box corners', () => {
    let draft = newDraft('rectangle', bounds);
    assert.deepEqual(draft.cursor, [60, 40]);
    draft = add(draft, 140, 100);
    draft = add(draft, -10, -10);
    assert.deepEqual(finish(draft), [0, 0, 120, 80]);
    assert.throws(() => place(draft), /two corners/);
    assert.throws(() => clampPoint([NaN, 0], bounds), /finite/);
});

test('edits existing vertices without losing subpixel coordinates', () => {
    const original = newDraft('polygon', bounds, [1.25, 2, 30, 10, 20, 35]);
    const updated = add(selectVertex(original, 1), 35, 12.75);
    assert.deepEqual(finish(updated), [1.25, 2, 35, 12.75, 20, 35]);
    assert.deepEqual(finish(original), [1.25, 2, 30, 10, 20, 35]);
    assert.throws(() => newDraft('polygon', bounds, [1, 2, 3]), /incomplete/);
    assert.throws(() => newDraft('rectangle', bounds, [1, 2, 121, 5]), /outside/);
});

test('undoes a draft vertex and rejects degenerate geometry', () => {
    const a = add(newDraft('polygon', bounds), 10, 10);
    const b = add(a, 20, 20);
    const c = add(b, 30, 30);
    assert.throws(() => finish(c), /area/);
    const duplicate = add(removeLast(c), 10, 10);
    assert.throws(() => finish(duplicate), /distinct/);
    const fixed = add(removeLast(c), 10, 30);
    assert.deepEqual(finish(fixed), [10, 10, 20, 20, 10, 30]);
    assert.throws(() => finish(b), /three/);
    assert.throws(() => finish(add(add(newDraft('rectangle', bounds), 1, 1), 1, 2)), /positive width/);
});
