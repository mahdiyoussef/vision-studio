import type { Feature, FeatureCollection, Geometry } from 'geojson';
import type { Annotation, ProjectClass } from '@vision-studio/shared-types';
import type { GeoBounds, GeoReference } from '@/features/geoai/api/geoApi';
import type { InferenceResult } from '@/services/studioApi';

type Coordinate = [number, number];
type ProjectPoint = (point: Coordinate) => Coordinate;
type Box = Annotation['bbox'];
export type GeoFeature = Feature<Geometry, {
  layer: 'footprint' | 'annotation' | 'prediction';
  media_id: string;
  annotation_id?: string;
  label?: string;
  shape?: Annotation['annotation_type'];
  model_generated?: boolean;
  confidence?: number;
  execution_mode?: InferenceResult['execution_mode'];
  model_version_id?: string | null;
}>;

function polygon(vertices: Coordinate[]): Geometry {
  const [x, y] = vertices[0];
  const area = vertices.reduce((total, [a, b], index) => {
    const [c, d] = vertices[(index + 1) % vertices.length];
    return total + (a - x) * (d - y) - (c - x) * (b - y);
  }, 0);
  const ring = area < 0 ? vertices.slice().reverse() : vertices;
  return { type: 'Polygon', coordinates: [[...ring, ring[0]]] };
}

export function footprint({ media_id, west, south, east, north }: GeoReference): GeoFeature {
  return {
    type: 'Feature', id: media_id,
    geometry: polygon([[west, south], [east, south], [east, north], [west, north]]),
    properties: { layer: 'footprint', media_id },
  };
}

function projectPixels(bounds: GeoBounds, width: number, height: number): ProjectPoint {
  return ([x, y]) => [
    bounds.west + (bounds.east - bounds.west) * (Math.min(1, Math.max(0, x / width))),
    bounds.north - (bounds.north - bounds.south) * (Math.min(1, Math.max(0, y / height))),
  ];
}

function boxGeometry({ x, y, w, h }: Box, project: ProjectPoint): Geometry | undefined {
  if (![x, y, w, h].every(Number.isFinite) || w <= 0 || h <= 0) return;
  const vertices: Coordinate[] = [[x, y], [x, y + h], [x + w, y + h], [x + w, y]];
  const projected = vertices.map(project);
  if (projected[0][0] === projected[2][0] || projected[0][1] === projected[2][1]) return;
  return polygon(projected);
}

function pointPairs(value: unknown): Coordinate[] | undefined {
  if (!Array.isArray(value) || !value.every((pair) =>
    Array.isArray(pair) && pair.length === 2 && pair.every(Number.isFinite))) return;
  return value as Coordinate[];
}

function annotationGeometry(annotation: Annotation, project: ProjectPoint): Geometry | undefined {
  if (annotation.annotation_type === 'box') return boxGeometry(annotation.bbox, project);
  const points = pointPairs(annotation.coordinates?.points);
  if (!points?.length) return;
  switch (annotation.annotation_type) {
    case 'point':
      return { type: 'Point', coordinates: project(points[0]) };
    case 'line':
    case 'polyline':
      return points.length >= 2 ? { type: 'LineString', coordinates: points.map(project) } : undefined;
    case 'polygon':
      return points.length >= 3 ? polygon(points.map(project)) : undefined;
    case 'circle': {
      if (points.length !== 2) return;
      const [[x, y], [edgeX, edgeY]] = points;
      const radius = Math.hypot(edgeX - x, edgeY - y);
      if (radius === 0) return;
      return polygon(Array.from({ length: 32 }, (_, index) => {
        const angle = index * Math.PI / 16;
        return project([x + radius * Math.cos(angle), y + radius * Math.sin(angle)]);
      }));
    }
  }
}

export function projectImageFeatures(
  reference: GeoReference,
  width: number,
  height: number,
  annotations: Annotation[],
  classes: ProjectClass[],
  result?: InferenceResult,
): GeoFeature[] {
  if (width <= 0 || height <= 0 || !Number.isFinite(width) || !Number.isFinite(height)) return [];
  const project = projectPixels(reference, width, height);
  const labels = new Map(classes.map((label) => [label.id, label.name]));
  const features: GeoFeature[] = [];
  for (const annotation of annotations) {
    const geometry = annotationGeometry(annotation, project);
    if (geometry) {
      features.push({
        type: 'Feature', id: annotation.id, geometry,
        properties: {
          layer: 'annotation', media_id: reference.media_id, annotation_id: annotation.id, label: labels.get(annotation.project_class_id),
          shape: annotation.annotation_type, model_generated: annotation.is_model_generated,
        },
      });
    }
  }
  for (const [index, detection] of (result?.detections ?? []).entries()) {
    const geometry = boxGeometry(detection.bbox, project);
    if (geometry) {
      features.push({
        type: 'Feature', id: `prediction-${index + 1}`, geometry,
        properties: {
          layer: 'prediction', media_id: reference.media_id, label: detection.class_name,
          confidence: detection.confidence, execution_mode: result?.execution_mode,
          model_version_id: result?.model_version_id,
        },
      });
    }
  }
  return features;
}

export function imageFeatureCollection(reference: GeoReference, features: GeoFeature[]): FeatureCollection {
  const { west, south, east, north } = reference;
  return {
    type: 'FeatureCollection',
    bbox: [west, south, east, north],
    features: [footprint(reference), ...features],
  };
}
