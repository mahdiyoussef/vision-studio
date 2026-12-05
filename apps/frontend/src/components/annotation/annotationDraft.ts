import type { AnnotationSnapshot } from '@/api/mediaApi';
import type { CanvasAnnotation } from './annotationGeometry';
import type { AnnotationHistory } from './annotationHistory';

interface Draft {
  base: AnnotationSnapshot;
  annotations: CanvasAnnotation[];
}

type DraftWindow = Window & { electronAPI?: {
  sameOriginApi?: boolean;
  readAnnotationDraft: (id: string) => Promise<string | null>;
  writeAnnotationDraft: (id: string, value: string | null) => Promise<void>;
} };

const draftKey = (mediaId: string) => `visionstudio.annotation-draft.v1.${mediaId}`;

export async function readAnnotationDraft(mediaId: string): Promise<Draft | null> {
  const desktop = (window as DraftWindow).electronAPI;
  const value = desktop?.sameOriginApi
    ? await desktop.readAnnotationDraft(mediaId)
    : window.localStorage.getItem(draftKey(mediaId));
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
  const desktop = (window as DraftWindow).electronAPI;
  if (desktop?.sameOriginApi) {
    await desktop.writeAnnotationDraft(mediaId, value);
  } else if (value === null) {
    window.localStorage.removeItem(draftKey(mediaId));
  } else {
    window.localStorage.setItem(draftKey(mediaId), value);
  }
}
