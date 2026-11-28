import type { AnnotationShape } from '@vision-studio/shared-types';

export type Point = [number, number];
export type Shape = AnnotationShape;
export type ImageBounds = { width: number; height: number };
export type Box = { x: number; y: number; w: number; h: number };

export const shapeTools = {
  box: { label: 'Rectangle', minimum: 2, maximum: 2, help: 'Drag from one corner to the opposite corner.' },
  polygon: { label: 'Polygon', minimum: 3, maximum: 512, help: 'Click to place at least three vertices. Click the first vertex, double-click the last one, or use Finish shape.' },
  circle: { label: 'Circle', minimum: 2, maximum: 2, help: 'Drag from the center to the edge of the circle.' },
  point: { label: 'Point', minimum: 1, maximum: 1, help: 'Click the image to place a landmark.' },
  line: { label: 'Line', minimum: 2, maximum: 2, help: 'Click the start and end points, or drag between them.' },
  polyline: { label: 'Polyline', minimum: 2, maximum: 512, help: 'Click to place connected points. Double-click the last point or use Finish shape.' },
} satisfies Record<Shape, { label: string; minimum: number; maximum: number; help: string }>;

export interface CanvasAnnotation {
  id: string;
  project_class_id: string;
  annotation_type: Shape;
  coordinates: Partial<Box> & { points?: (Point | { x: number; y: number })[] };
  bbox: Box;
  area: number;
  is_model_generated?: boolean;
}

export function clampImagePoint([x, y]: Point, { width, height }: ImageBounds): Point {
  return [Math.max(0, Math.min(width, x)), Math.max(0, Math.min(height, y))];
}

export function annotationPoints(annotation: CanvasAnnotation): Point[] {
  if (annotation.annotation_type === 'box') {
    const { x, y, w, h } = annotation.bbox;
    return [[x, y], [x + w, y + h]];
  }
  return (annotation.coordinates.points ?? []).map((point) =>
    Array.isArray(point) ? point : [point.x, point.y]
  );
}

const distance = (a: Point, b: Point) => Math.hypot(a[0] - b[0], a[1] - b[1]);

export function clampCircleEdge(center: Point, edge: Point, image: ImageBounds): Point {
  const [x, y] = center;
  const radius = distance(center, edge);
  const limit = Math.max(0, Math.min(x, y, image.width - x, image.height - y));
  if (radius <= limit) return edge;
  const scale = limit / radius;
  return [x + (edge[0] - x) * scale, y + (edge[1] - y) * scale];
}

function polygonCrosses(points: Point[]) {
  const orient = (a: Point, b: Point, c: Point) => Math.sign((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]));
  const contains = (a: Point, b: Point, c: Point) =>
    c[0] >= Math.min(a[0], b[0]) && c[0] <= Math.max(a[0], b[0]) &&
    c[1] >= Math.min(a[1], b[1]) && c[1] <= Math.max(a[1], b[1]);
  for (let i = 0; i < points.length; i++) {
    const a = points[i], b = points[(i + 1) % points.length];
    for (let j = i + 2; j < points.length; j++) {
      if (i === 0 && j === points.length - 1) continue;
      const c = points[j], d = points[(j + 1) % points.length];
      const abc = orient(a, b, c), abd = orient(a, b, d), cda = orient(c, d, a), cdb = orient(c, d, b);
      if ((abc * abd < 0 && cda * cdb < 0) ||
          (abc === 0 && contains(a, b, c)) || (abd === 0 && contains(a, b, d)) ||
          (cda === 0 && contains(c, d, a)) || (cdb === 0 && contains(c, d, b))) return true;
    }
  }
  return false;
}

export function shapeGeometry(type: Shape, points: Point[], bounds?: ImageBounds) {
  const { minimum, maximum } = shapeTools[type];
  if (points.length < minimum || points.length > maximum ||
    points.some((point, index) => point.some((value) => !Number.isFinite(value)) ||
      (index > 0 && distance(point, points[index - 1]) === 0))) return null;

  const xs = points.map(([x]) => x);
  const ys = points.map(([, y]) => y);
  const x = Math.min(...xs);
  const y = Math.min(...ys);
  let bbox = { x, y, w: Math.max(...xs) - x, h: Math.max(...ys) - y };
  let area = 0;
  if (type === 'box') {
    area = bbox.w * bbox.h;
  } else if (type === 'circle') {
    const [center, edge] = points;
    const radius = distance(center, edge);
    bbox = { x: center[0] - radius, y: center[1] - radius, w: radius * 2, h: radius * 2 };
    area = Math.PI * radius ** 2;
  } else if (type === 'polygon') {
    if (new Set(points.map(([px, py]) => `${px},${py}`)).size !== points.length || polygonCrosses(points)) return null;
    area = Math.abs(points.reduce((sum, [px, py], index) => {
      const [nx, ny] = points[(index + 1) % points.length];
      return sum + (px - x) * (ny - y) - (nx - x) * (py - y);
    }, 0)) / 2;
  }
  if (area === 0 && (type === 'box' || type === 'circle' || type === 'polygon')) return null;
  if (bounds && (bbox.x < -1e-6 || bbox.y < -1e-6 ||
    bbox.x + bbox.w > bounds.width + 1e-6 || bbox.y + bbox.h > bounds.height + 1e-6)) return null;
  return { bbox, coordinates: type === 'box' ? bbox : { points }, area };
}

export function translateShape(points: Point[], bbox: Box, [dx, dy]: Point, image: ImageBounds): Point[] {
  const x = Math.max(-bbox.x, Math.min(dx, image.width - bbox.x - bbox.w));
  const y = Math.max(-bbox.y, Math.min(dy, image.height - bbox.y - bbox.h));
  return points.map(([px, py]) => [px + x, py + y]);
}

export function nearestEdgePoint(points: Point[], target: Point, closed: boolean, tolerance: number) {
  let match: { index: number; point: Point } | undefined;
  let closest = tolerance;
  for (let index = 0; index < (closed ? points.length : points.length - 1); index++) {
    const [x, y] = points[index];
    const [nextX, nextY] = points[(index + 1) % points.length];
    const dx = nextX - x, dy = nextY - y;
    const amount = ((target[0] - x) * dx + (target[1] - y) * dy) / (dx * dx + dy * dy);
    if (amount <= 0 || amount >= 1) continue;
    const point: Point = [x + dx * amount, y + dy * amount];
    const separation = distance(point, target);
    if (separation < closest && distance(point, points[index]) > tolerance / 2 &&
      distance(point, points[(index + 1) % points.length]) > tolerance / 2) {
      match = { index: index + 1, point };
      closest = separation;
    }
  }
  return match;
}
