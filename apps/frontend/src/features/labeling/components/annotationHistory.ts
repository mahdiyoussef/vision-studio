import type { AnnotationSnapshot } from '@/features/media/api/mediaApi';
import type { CanvasAnnotation } from '../lib/annotationGeometry';

export interface AnnotationHistory {
  base: AnnotationSnapshot;
  entries: CanvasAnnotation[][];
  current: number;
}

export function startAnnotationHistory(base: AnnotationSnapshot): AnnotationHistory {
  return { base, entries: [base.annotations], current: 0 };
}

export function recordAnnotations(history: AnnotationHistory, annotations: CanvasAnnotation[]): AnnotationHistory {
  return { ...history, entries: [...history.entries.slice(0, history.current + 1), annotations], current: history.current + 1 };
}

export function stepAnnotationHistory(history: AnnotationHistory, direction: -1 | 1): AnnotationHistory {
  const current = Math.min(history.entries.length - 1, Math.max(0, history.current + direction));
  return { ...history, current };
}

export function annotationInputs(history: AnnotationHistory) {
  const savedIds = new Set(history.base.annotations.map((annotation) => annotation.id));
  return history.entries[history.current].map(({ id, is_model_generated, project_class_id, annotation_type, coordinates, bbox, area }) => ({
    id: savedIds.has(id) ? id : undefined,
    project_class_id, annotation_type, coordinates, bbox, area, is_model_generated: is_model_generated ?? false,
  }));
}
