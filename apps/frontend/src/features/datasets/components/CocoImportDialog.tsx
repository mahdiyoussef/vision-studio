import { useState } from 'react';
import type { Project } from '@vision-studio/shared-types';
import { importCocoAnnotations, type CocoImportReport } from '@/features/media/api/datasetImportApi';
import { Button } from '@/shared/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/shared/components/ui/dialog';

const pageSize = 20;

export function CocoImportDialog({ project, onClose, onImported }: {
  project: Project;
  onClose: () => void;
  onImported: (mediaIds: string[]) => void;
}) {
  const [file, setFile] = useState<File>();
  const [mapping, setMapping] = useState<Record<string, string | null>>({});
  const [report, setReport] = useState<CocoImportReport>();
  const [reviewed, setReviewed] = useState(false);
  const [page, setPage] = useState(0);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');

  async function submit(apply: boolean) {
    if (!file || pending || (apply && (!reviewed || !report?.revision))) return;
    setPending(true);
    setReviewed(false);
    setError('');
    try {
      const next = await importCocoAnnotations(project.id, file, mapping, apply ? report?.revision : undefined);
      setReport(next);
      setPage(0);
      setReviewed(!apply);
      if (apply) onImported(next.images.flatMap((image) => image.ready && image.media_id ? [image.media_id] : []));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'The import could not be completed.');
    } finally {
      setPending(false);
    }
  }

  return (
    <Dialog open onOpenChange={(open) => { if (!open && !pending) onClose(); }}>
      <DialogContent className="max-h-[88vh] max-w-3xl overflow-y-auto border-slate-800 bg-slate-900 text-slate-100">
        <DialogHeader>
          <DialogTitle>Import COCO annotations</DialogTitle>
          <DialogDescription className="text-slate-400">
            Import the images first. The preview matches unique filenames and dimensions, then shows which annotations can be added.
          </DialogDescription>
        </DialogHeader>
        <div className="flex flex-wrap items-end gap-3">
          <label className="grid gap-1 text-sm">COCO JSON file
            <input type="file" accept=".json,application/json" disabled={pending} className="rounded border border-slate-700 p-2 text-xs" onChange={(event) => {
              setFile(event.target.files?.[0]);
              setReport(undefined);
              setMapping({});
              setReviewed(false);
              setError('');
            }} />
          </label>
          <Button size="sm" disabled={!file || pending} onClick={() => void submit(false)}>Preview annotation import</Button>
        </div>
        {pending && <p role="status" className="text-xs text-slate-300">Processing the COCO dataset…</p>}
        {error && <p role="alert" className="text-sm text-rose-300">{error}</p>}
        {report && <>
          <fieldset disabled={pending} className="grid max-h-48 gap-2 overflow-y-auto rounded border border-slate-800 p-3 sm:grid-cols-2">
            <legend className="px-1 text-sm font-semibold">Class mapping</legend>
            {report.categories.map((category) => (
              <label key={category.id} className="grid gap-1 text-xs">COCO class {category.name} ({category.id})
                <select className="rounded border border-slate-700 bg-slate-950 p-2" value={(category.id in mapping ? mapping[category.id] : category.class_id) ?? ''} onChange={(event) => {
                  setMapping((previous) => ({ ...previous, [category.id]: event.target.value || null }));
                  setReviewed(false);
                }}>
                  <option value="">Skip this class</option>
                  {project.classes.map((label) => <option key={label.id} value={label.id}>{label.name}</option>)}
                </select>
              </label>
            ))}
          </fieldset>
          <section aria-label="Annotation import report" className="space-y-2">
            <p role="status" className="text-sm text-slate-300">
              {report.imported !== undefined ? `${report.imported} annotations imported`
                : reviewed ? `${report.ready} annotations ready to import` : 'Preview again to review the current mappings.'}
            </p>
            {!!report.orphan_annotations.length && <details className="text-xs text-amber-300">
              <summary>{report.orphan_annotations.length} annotations refer to missing image IDs</summary>
              <p className="break-all">{report.orphan_annotations.join(', ')}</p>
            </details>}
            <ul className="max-h-60 space-y-1 overflow-y-auto text-xs">
              {report.images.slice(page * pageSize, (page + 1) * pageSize).map((image) => (
                <li key={image.image_id} className="rounded border border-slate-800 bg-slate-950 p-2">
                  <p className="break-all font-medium">{image.filename}</p>
                  <p className="text-slate-400">
                    {image.ready} {report.imported === undefined ? 'ready' : 'imported'} · {image.duplicates} duplicates · {image.issues.length} skipped
                    {image.reason && ` · ${image.reason}`}
                  </p>
                  {!!image.issues.length && <details className="mt-1 text-amber-300">
                    <summary>Skipped annotations for {image.filename}</summary>
                    <ul className="ml-3">{image.issues.map((issue) => <li key={issue.annotation_id}>#{issue.annotation_id} · {issue.reason}</li>)}</ul>
                  </details>}
                </li>
              ))}
            </ul>
            {report.images.length > pageSize && <div className="flex items-center gap-3 text-xs">
              <Button size="sm" variant="outline" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous images</Button>
              <span>Page {page + 1} of {Math.ceil(report.images.length / pageSize)}</span>
              <Button size="sm" variant="outline" disabled={(page + 1) * pageSize >= report.images.length} onClick={() => setPage(page + 1)}>Next images</Button>
            </div>}
          </section>
          <Button size="sm" className="justify-self-start" disabled={!reviewed || !report.ready || pending} onClick={() => void submit(true)}>
            Import reviewed annotations
          </Button>
        </>}
      </DialogContent>
    </Dialog>
  );
}
