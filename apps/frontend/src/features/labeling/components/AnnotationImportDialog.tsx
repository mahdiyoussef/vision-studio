import { useState } from 'react';
import {
  applyExternalAnnotations,
  type AnnotationImportPreview,
} from '@/services/studioApi';
import type { Project } from '@vision-studio/shared-types';
import { Button } from '@/shared/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/shared/components/ui/dialog';

export function AnnotationImportDialog({
  project,
  mediaId,
  file,
  preview,
  onClose,
  onImported,
}: {
  project: Project;
  mediaId: string;
  file: File;
  preview: AnnotationImportPreview;
  onClose: () => void;
  onImported: (result: { imported_annotations: number; new_classes_created: string[] }) => void;
}) {
  const [mapping, setMapping] = useState<Record<string, string | null>>(
    Object.fromEntries(preview.categories.map((category) => [
      category.name,
      category.class_id,
    ])),
  );
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');

  async function apply() {
    setPending(true);
    setError('');
    try {
      onImported(await applyExternalAnnotations(
        project.id,
        mediaId,
        file,
        mapping,
        preview.revision,
      ));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not apply this annotation import.');
    } finally {
      setPending(false);
    }
  }

  return (
    <Dialog open onOpenChange={(open) => { if (!open && !pending) onClose(); }}>
      <DialogContent className="max-w-2xl border-slate-800 bg-slate-900 text-slate-100">
        <DialogHeader>
          <DialogTitle>Review annotation import</DialogTitle>
          <DialogDescription className="text-slate-400">
            Previewing {preview.format} geometry for this image. Review label mappings before saving.
          </DialogDescription>
        </DialogHeader>
        <fieldset disabled={pending} className="grid max-h-48 gap-2 overflow-y-auto rounded border border-slate-800 p-3 sm:grid-cols-2">
          <legend className="px-1 text-sm font-semibold">Class mapping</legend>
          {preview.categories.map((category) => (
            <label key={category.name} className="grid gap-1 text-xs">
              {category.name} ({category.count})
              <select
                className="rounded border border-slate-700 bg-slate-950 p-2"
                value={mapping[category.name] ?? ''}
                onChange={(event) => setMapping((previous) => ({
                  ...previous,
                  [category.name]: event.target.value || null,
                }))}
              >
                <option value="">Skip this label</option>
                {project.classes.map((label) => (
                  <option key={label.id} value={label.id}>{label.name}</option>
                ))}
              </select>
            </label>
          ))}
        </fieldset>
        <section className="space-y-1 text-xs" aria-label="Annotation import shapes">
          <p role="status">{preview.ready} shapes ready · {preview.losses.length} labels need review</p>
          <ul className="max-h-40 space-y-1 overflow-y-auto rounded border border-slate-800 p-2">
            {preview.shapes.map((shape) => (
              <li key={shape.index} className="flex justify-between gap-2">
                <span>{shape.class_name} · {shape.annotation_type} #{shape.index + 1}</span>
                <span className={shape.status === 'mapped' ? 'text-emerald-300' : 'text-amber-300'}>
                  {shape.status === 'mapped' ? 'Mapped' : 'New label'}
                </span>
              </li>
            ))}
          </ul>
        </section>
        {error && <p role="alert" className="text-xs text-rose-300">{error}</p>}
        <DialogFooter>
          <Button size="sm" variant="outline" disabled={pending} onClick={onClose}>Cancel</Button>
          <Button size="sm" disabled={pending} onClick={() => void apply()}>
            {pending ? 'Importing…' : 'Import reviewed annotations'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
