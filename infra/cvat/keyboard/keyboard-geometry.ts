// SPDX-License-Identifier: MIT

export type Shape = 'rectangle' | 'polygon';
export type Point = readonly [number, number];
export type Bounds = { width: number; height: number };
export type Draft = {
    shape: Shape;
    cursor: Point;
    vertices: readonly Point[];
    selected: number | null;
};

export function clampPoint(point: Point, bounds: Bounds): Point {
    if (!Number.isFinite(point[0]) || !Number.isFinite(point[1]) ||
        !Number.isFinite(bounds.width) || !Number.isFinite(bounds.height) ||
        bounds.width <= 0 || bounds.height <= 0) {
        throw new Error('Use finite coordinates on a loaded image.');
    }
    return [Math.min(bounds.width, Math.max(0, point[0])), Math.min(bounds.height, Math.max(0, point[1]))];
}

export function newDraft(shape: Shape, bounds: Bounds, coordinates: readonly number[] = []): Draft {
    const cursor = clampPoint([Math.floor(bounds.width / 2), Math.floor(bounds.height / 2)], bounds);
    if (coordinates.length % 2) {
        throw new Error('The shape has incomplete coordinate pairs.');
    }
    const vertices: Point[] = [];
    for (let index = 0; index < coordinates.length; index += 2) {
        const point: Point = [coordinates[index], coordinates[index + 1]];
        const clamped = clampPoint(point, bounds);
        if (clamped[0] !== point[0] || clamped[1] !== point[1]) {
            throw new Error('This shape contains coordinates outside the current image.');
        }
        vertices.push(point);
    }
    return { shape, vertices, cursor: vertices[0] ?? cursor, selected: vertices.length ? 0 : null };
}

export function aim(draft: Draft, point: Point, bounds: Bounds): Draft {
    return { ...draft, cursor: clampPoint(point, bounds) };
}

export function selectVertex(draft: Draft, selected: number): Draft {
    const point = draft.vertices[selected];
    return point ? { ...draft, selected, cursor: point } : draft;
}

export function place(draft: Draft): Draft {
    if (draft.selected !== null) {
        return {
            ...draft,
            vertices: draft.vertices.map((point, index) => (index === draft.selected ? draft.cursor : point)),
            selected: null,
        };
    }
    if (draft.shape === 'rectangle' && draft.vertices.length === 2) {
        throw new Error('The box already has two corners. Select a corner to move it.');
    }
    return { ...draft, vertices: [...draft.vertices, draft.cursor] };
}

export function removeLast(draft: Draft): Draft {
    return { ...draft, vertices: draft.vertices.slice(0, -1), selected: null };
}

export function finish(draft: Draft): number[] {
    const { vertices, shape } = draft;
    if (shape === 'rectangle') {
        if (vertices.length !== 2) throw new Error('Place two corners to finish the box.');
        const [[x1, y1], [x2, y2]] = vertices;
        if (x1 === x2 || y1 === y2) throw new Error('Give the box a positive width and height.');
        return [Math.min(x1, x2), Math.min(y1, y2), Math.max(x1, x2), Math.max(y1, y2)];
    }
    if (vertices.length < 3) throw new Error('Place at least three vertices to finish the polygon.');
    if (new Set(vertices.map((point) => point.join(','))).size !== vertices.length) {
        throw new Error('Each polygon vertex needs a distinct position.');
    }
    const twiceArea = vertices.reduce((area, [x1, y1], index) => {
        const [x2, y2] = vertices[(index + 1) % vertices.length];
        return area + (x1 * y2) - (x2 * y1);
    }, 0);
    if (!twiceArea) throw new Error('Give the polygon a positive area.');
    return vertices.flat();
}
