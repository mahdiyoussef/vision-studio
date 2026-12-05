import { expect, it } from 'vitest';
import { annotationInputs, recordAnnotations, startAnnotationHistory, stepAnnotationHistory } from './annotationHistory';
import { readAnnotationDraft, writeAnnotationDraft } from './annotationDraft';
import type { Annotation } from '@vision-studio/shared-types';

const bbox = { x: 1, y: 2, w: 3, h: 4 };
const model: Annotation = {
  id: 'saved', media_id: 'media', project_class_id: 'label', annotation_type: 'box',
  coordinates: bbox, bbox, area: 12, is_model_generated: true,
};
const base = { revision: '"revision"', annotations: [model] };

it('saves persisted IDs, omits new IDs, and preserves provenance through undo and redo', () => {
  const history = recordAnnotations(startAnnotationHistory(base), [
    { ...model, project_class_id: 'second' },
    { ...model, id: 'local', is_model_generated: false },
  ]);
  expect(annotationInputs(history).map(({ id, is_model_generated }) => [id, is_model_generated]))
    .toEqual([['saved', true], [undefined, false]]);
  const undone = stepAnnotationHistory(history, -1);
  expect(annotationInputs(undone)).toHaveLength(1);
  expect(stepAnnotationHistory(undone, 1)).toEqual(history);
  const branched = recordAnnotations(undone, []);
  expect(stepAnnotationHistory(branched, 1)).toEqual(branched);
  expect(annotationInputs(branched)).toEqual([]);
});

it('restores the edited snapshot and revision from storage and clears it after save', async () => {
  const media = 'draft-roundtrip';
  const history = recordAnnotations(startAnnotationHistory(base), [{ ...model, project_class_id: 'corrected' }]);
  await writeAnnotationDraft(media, history);
  expect(await readAnnotationDraft(media)).toEqual({ base, annotations: history.entries[1] });
  await writeAnnotationDraft(media, null);
  expect(await readAnnotationDraft(media)).toBeNull();
});
