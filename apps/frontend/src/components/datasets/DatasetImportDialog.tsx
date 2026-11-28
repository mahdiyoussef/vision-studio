import { useEffect, useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog';
import { applyImportBatch, listImports, previewImport, type ImportSession } from '@/api/datasetImportApi';

interface Props {
  projectId: string;
  open: boolean;
  onClose: () => void;
  onImported: () => void;
}

const statuses = { ready: 'Ready', skipped: 'Skipped', duplicate: 'Duplicate', imported: 'Imported' };

export function DatasetImportDialog({ projectId, open, onClose, onImported }: Props) {
  const [sessions, setSessions] = useState<ImportSession[]>([]);
  const [selected, setSelected] = useState<ImportSession>();
  const [phase, setPhase] = useState<'scanning' | 'applying'>();
  const [error, setError] = useState('');
  const folder = useRef<HTMLInputElement | null>(null);
  const archive = useRef<HTMLInputElement>(null);
  const pauseRequested = useRef(false);

  useEffect(() => {
    if (!open) return;
    let active = true;
    listImports(projectId).then((jobs) => {
      if (active) setSessions(jobs);
    }).catch((cause: unknown) => {
      if (active) setError(cause instanceof Error ? cause.message : 'Could not load saved imports.');
    });
    return () => { active = false; };
  }, [projectId, open]);

  const record = (session: ImportSession) => {
    setSelected(session);
    setSessions((current) => current.some((job) => job.id === session.id)
      ? current.map((job) => job.id === session.id ? session : job)
      : [session, ...current]);
  };

  const scan = async (input: HTMLInputElement) => {
    if (!input.files?.length) return;
    const files = input.files;
    setError('');
    setPhase('scanning');
    try { record(await previewImport(projectId, files)); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not scan this import.'); }
    finally { setPhase(undefined); input.value = ''; }
  };

  const apply = async () => {
    if (!selected || phase) return;
    const id = selected.id;
    pauseRequested.current = false;
    setError('');
    setPhase('applying');
    try {
      let update = selected;
      while (!pauseRequested.current && update.remaining > 0) {
        const next = await applyImportBatch(projectId, id);
        record(next);
        if (next.remaining >= update.remaining) throw new Error('The import made no progress. Try resuming it.');
        update = next;
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Import interrupted. Select the saved session to resume.');
    } finally {
      setPhase(undefined);
      onImported();
    }
  };

  return (
    <Dialog open={open} onOpenChange={(next) => { if (!next && !phase) onClose(); }}>
      <DialogContent className="max-w-2xl border-slate-800 bg-slate-900 text-slate-100" onEscapeKeyDown={(event) => { if (phase) event.preventDefault(); }}>
        <DialogTitle>Import dataset images</DialogTitle>
        <DialogDescription className="text-xs text-slate-300">Scan a folder or ZIP before adding images to the project. Paused imports can be resumed.</DialogDescription>
        <input hidden type="file" multiple aria-label="Folder files" ref={(input) => {
          folder.current = input;
          input?.setAttribute('webkitdirectory', '');
        }} onChange={(event) => void scan(event.currentTarget)} />
        <input hidden type="file" accept=".zip,application/zip" aria-label="ZIP archive" ref={archive}
          onChange={(event) => void scan(event.currentTarget)} />
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" disabled={!!phase} onClick={() => folder.current?.click()}>Choose folder</Button>
          <Button size="sm" variant="outline" disabled={!!phase} onClick={() => archive.current?.click()}>Choose ZIP</Button>
        </div>
        {sessions.length > 0 && (
          <label className="block text-xs">Saved import
            <select className="mt-1 block w-full rounded border border-slate-700 bg-slate-950 p-2" value={selected?.id ?? ''} disabled={!!phase}
              onChange={(event) => setSelected(sessions.find((job) => job.id === event.target.value))}>
              <option value="">Choose a saved import</option>
              {sessions.map((job) => <option key={job.id} value={job.id}>{new Date(job.created_at).toLocaleString()} · {job.entries.length} files · {job.remaining} remaining</option>)}
            </select>
          </label>
        )}
        {selected && (
          <div className="space-y-2 text-xs">
            <p role="status">{selected.remaining} ready · {selected.entries.filter((row) => row.status === 'imported').length} imported</p>
            <ul className="max-h-56 space-y-1 overflow-y-auto rounded border border-slate-800 p-2" aria-label="File outcomes">
              {selected.entries.map((item, index) => (
                <li key={`${item.name}-${index}`} className="flex items-start justify-between gap-3 rounded bg-slate-950 px-2 py-1">
                  <span className="break-all">{item.name}</span>
                  <span className="shrink-0 text-slate-300">{statuses[item.status]}{item.width && ` · ${item.width} × ${item.height}`}{(item.orientation ?? 1) > 1 && ' · Orientation corrected'}{item.reason && ` · ${item.reason}`}</span>
                </li>
              ))}
            </ul>
            <div className="flex items-center gap-2">
              {phase === 'applying'
                ? <Button size="sm" variant="outline" onClick={() => { pauseRequested.current = true; }}>Pause after current batch</Button>
                : <Button size="sm" disabled={!!phase || !selected.remaining} onClick={() => void apply()}>Import remaining files</Button>}
            </div>
          </div>
        )}
        {phase === 'scanning' && <p role="status" className="text-xs">Scanning files…</p>}
        {error && <p role="alert" className="text-xs text-rose-300">{error}</p>}
      </DialogContent>
    </Dialog>
  );
}
