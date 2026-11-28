import { describe, expect, it } from 'vitest';
import { annotationPoints, clampCircleEdge, clampImagePoint, nearestEdgePoint, shapeGeometry, translateShape } from './annotationGeometry';

describe('annotation geometry', () => {
  it('normalizes reversed box corners and clamps coordinates to the image', () => {
    expect(clampImagePoint([-10, 500], { width: 100, height: 80 })).toEqual([0, 80]);
    expect(shapeGeometry('box', [[90, 80], [10, 20]])).toEqual({
      bbox: { x: 10, y: 20, w: 80, h: 60 },
      coordinates: { x: 10, y: 20, w: 80, h: 60 },
      area: 4800,
    });
  });

  it('computes exact concave polygon area for either winding', () => {
    const geometry = shapeGeometry('polygon', [[0, 0], [20, 0], [10, 5], [20, 10], [0, 10]]);
    expect(geometry?.bbox).toEqual({ x: 0, y: 0, w: 20, h: 10 });
    expect(geometry?.area).toBe(150);
    expect(shapeGeometry('polygon', [[0, 10], [20, 10], [10, 5], [20, 0], [0, 0]])?.area).toBe(150);
  });

  it('rejects duplicate, collinear, incomplete and non-finite geometry', () => {
    expect(shapeGeometry('box', [[10, 20], [10, 40]])).toBeNull();
    expect(shapeGeometry('box', [[1, 1], [Infinity, 3]])).toBeNull();
    expect(shapeGeometry('polygon', [[1, 1], [2, 2]])).toBeNull();
    expect(shapeGeometry('polygon', [[1, 1], [2, 5], [3, 3], [1, 1]])).toBeNull();
    expect(shapeGeometry('polygon', [[1, 1], [2, 2], [3, 3]])).toBeNull();
  });

  it('reads both saved polygon vertex formats', () => {
    expect(annotationPoints({
      id: 'id', project_class_id: 'label', annotation_type: 'polygon',
      coordinates: { points: [[0, 0], { x: 10, y: 0 }, [0, 10]] },
      bbox: { x: 0, y: 0, w: 10, h: 10 }, area: 50,
    })).toEqual([[0, 0], [10, 0], [0, 10]]);
  });

  it('preserves point and line geometry without inventing object areas', () => {
    expect(shapeGeometry('point', [[5, 7]])).toEqual({
      bbox: { x: 5, y: 7, w: 0, h: 0 }, coordinates: { points: [[5, 7]] }, area: 0,
    });
    expect(shapeGeometry('line', [[2, 3], [10, 3]])?.bbox).toEqual({ x: 2, y: 3, w: 8, h: 0 });
    expect(shapeGeometry('polyline', [[2, 3], [10, 3], [2, 3]])?.area).toBe(0);
  });

  it('clips the circle radius and keeps the shape intact when dragged to an edge', () => {
    const image = { width: 60, height: 40 };
    const center: [number, number] = [15, 10];
    expect(shapeGeometry('circle', [center, [35, 10]], image)).toBeNull();
    const edge = clampCircleEdge(center, [35, 10], image);
    expect(edge).toEqual([25, 10]);
    const points = [center, edge];
    const circle = shapeGeometry('circle', points, image)!;
    expect(circle.area).toBeCloseTo(100 * Math.PI);
    expect(translateShape(points, circle.bbox, [-50, 50], image)).toEqual([[10, 30], [20, 30]]);
  });

  it('rejects a crossing with nonzero polygon area and projects new vertices to the edge', () => {
    expect(shapeGeometry('polygon', [[0, 0], [16, 13], [0, 8], [12, 0]])).toBeNull();
    expect(nearestEdgePoint([[10, 10], [80, 10], [30, 60]], [50, 12], true, 5)).toEqual({ index: 1, point: [50, 10] });
    expect(nearestEdgePoint([[10, 10], [80, 10]], [10, 11], false, 5)).toBeUndefined();
  });
});
