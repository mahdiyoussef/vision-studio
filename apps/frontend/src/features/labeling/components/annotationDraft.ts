import type { AnnotationSnapshot } from '@/features/media/api/mediaApi';
import type { CanvasAnnotation } from '../lib/annotationGeometry';
import type { AnnotationHistory } from './annotationHistory';

interface Draft {
  base: AnnotationSnapshot;
  annotations: CanvasAnnotation[];
}

const draftKey = (mediaId: string) => `visionstudio.annotation-draft.v1.${mediaId}`;

export async function readAnnotationDraft(mediaId: string): Promise<Draft | null> {
  const value = window.localStorage.getItem(draftKey(mediaId));
  if (!value) return null;
  const draft = JSON.parse(value) as Draft;
  if (typeof draft?.base?.revision !== 'string' || !Array.isArray(draft.base.annotations) || !Array.isArray(draft.annotations)) {
    throw new Error('The annotation draft is unreadable.');
  }
  return draft;
}

export async function writeAnnotationDraft(mediaId: string, history: AnnotationHistory | null): Promise<void> {
  const value = history && history.current > 0
    ? JSON.stringify({ base: history.base, annotations: history.entries[history.current] })
    : null;
  if (value === null) {
    window.localStorage.removeItem(draftKey(mediaId));
  } else {
    window.localStorage.setItem(draftKey(mediaId), value);
  }
}
