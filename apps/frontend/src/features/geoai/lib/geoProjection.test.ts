import { describe, expect, it } from 'vitest';
import type { Annotation, ProjectClass } from '@vision-studio/shared-types';
import type { InferenceResult } from '@/services/studioApi';
import { footprint, imageFeatureCollection, projectImageFeatures } from './geoProjection';

const bounds = { media_id: 'photo', west: -8, east: -4, south: 34, north: 36 };
const classes: ProjectClass[] = [{ id: 'label', project_id: 'project', name: 'Manhole', color: '#fac096' }];

function annotation(shape: Annotation['annotation_type'], points: unknown): Annotation {
  return {
    id: shape, media_id: 'photo', project_class_id: 'label', annotation_type: shape,
    coordinates: { points }, bbox: { x: 0, y: 10, w: 100, h: 30 }, area: 0,
    is_model_generated: false,
  };
}

describe('north-up WGS84 image projection', () => {
  it('maps image corners and landmarks in longitude-latitude order', () => {
    const [point, line, polyline] = projectImageFeatures(bounds, 200, 100, [
      annotation('point', [[150, 25]]),
      annotation('line', [[0, 0], [200, 100]]),
      annotation('polyline', [[0, 0], [100, 50], [200, 100]]),
    ], classes);
    expect(point.geometry).toEqual({ type: 'Point', coordinates: [-5, 35.5] });
    expect(point.properties).toMatchObject({ layer: 'annotation', media_id: 'photo', annotation_id: 'point', label: 'Manhole', shape: 'point' });
    expect(line.geometry).toEqual({ type: 'LineString', coordinates: [[-8, 36], [-4, 34]] });
    expect(polyline.geometry).toEqual({ type: 'LineString', coordinates: [[-8, 36], [-6, 35], [-4, 34]] });
  });

  it('closes polygon rings and normalizes winding for boxes, polygons, circles, and footprints', () => {
    const [box, polygon, circle] = projectImageFeatures(bounds, 200, 100, [
      annotation('box', []),
      annotation('polygon', [[0, 0], [200, 0], [200, 100], [0, 100]]),
      annotation('circle', [[100, 50], [125, 50]]),
    ], classes);
    for (const feature of [box, polygon, circle, footprint(bounds)]) {
      expect(feature.geometry.type).toBe('Polygon');
      if (feature.geometry.type !== 'Polygon') throw new Error('Expected an exterior ring');
      const [ring] = feature.geometry.coordinates;
      expect(ring[0]).toEqual(ring.at(-1));
      let area = 0;
      for (let index = 0; index < ring.length - 1; index++) {
        const [x, y] = ring[index];
        const [nextX, nextY] = ring[index + 1];
        area += x * nextY - nextX * y;
      }
      expect(area).toBeGreaterThan(0);
    }
    expect(circle.geometry).toMatchObject({ coordinates: [expect.arrayContaining([[-5.5, 35]])] });
  });

  it('clips partially outside boxes, omits outside and nonfinite detections, and records provenance', () => {
    const source = { class_id: 'label', class_name: 'Manhole', confidence: 0.8 };
    const result: InferenceResult = {
      execution_mode: 'demo', model_version_id: null, latency_ms: 1,
      detections: [
        { ...source, bbox: { x: -100, y: 0, w: 150, h: 50 } },
        { ...source, bbox: { x: 205, y: 0, w: 150, h: 50 } },
        { ...source, bbox: { x: Infinity, y: 0, w: 150, h: 50 } },
      ],
    };
    const features = projectImageFeatures(bounds, 200, 100, [], classes, result);
    expect(features).toHaveLength(1);
    expect(features[0].geometry).toEqual({
      type: 'Polygon', coordinates: [[[-8, 36], [-8, 35], [-7, 35], [-7, 36], [-8, 36]]],
    });
    expect(imageFeatureCollection(bounds, features)).toEqual({
      type: 'FeatureCollection', bbox: [-8, 34, -4, 36],
      features: [footprint(bounds), expect.objectContaining({
        properties: { layer: 'prediction', media_id: 'photo', label: 'Manhole', confidence: 0.8, execution_mode: 'demo', model_version_id: null },
      })],
    });
  });

  it('rejects invalid pixel dimensions and malformed legacy geometry', () => {
    expect(projectImageFeatures(bounds, 0, 100, [annotation('point', [[10, 10]])], classes)).toEqual([]);
    expect(projectImageFeatures(bounds, 200, 100, [
      annotation('point', [[10, NaN]]),
      annotation('polygon', [[10, 10], [50, 50]]),
      annotation('circle', [[10, 10], [10, 10]]),
      annotation('line', []),
    ], classes)).toEqual([]);
  });
});
