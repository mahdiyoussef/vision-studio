import { useEffect, useRef, useState } from 'react';
import { Button } from '@/shared/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/shared/components/ui/dialog';
import { applyImportBatch, listImports, previewImport, previewVideoImport, type ImportSession, type IntakeMetadata } from '@/features/media/api/datasetImportApi';
import { downloadJson } from '@/shared/lib/downloadJson';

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
  const [metadata, setMetadata] = useState<IntakeMetadata>({});
  const [manifest, setManifest] = useState<File>();
  const folder = useRef<HTMLInputElement | null>(null);
  const archive = useRef<HTMLInputElement>(null);
  const media = useRef<HTMLInputElement>(null);
  const video = useRef<HTMLInputElement>(null);
  const [videoSeconds, setVideoSeconds] = useState('1');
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
    const values: IntakeMetadata = {
      source: metadata.source?.trim() || undefined,
      license: metadata.license?.trim() || undefined,
      capture_group: metadata.capture_group?.trim() || undefined,
      split_hint: metadata.split_hint,
    };
    try { record(await previewImport(projectId, files, values, manifest)); }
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

  const scanVideo = async (input: HTMLInputElement) => {
    const file = input.files?.[0];
    if (!file) return;
    setError('');
    setPhase('scanning');
    const values: IntakeMetadata = {
      source: metadata.source?.trim() || undefined,
      license: metadata.license?.trim() || undefined,
      capture_group: metadata.capture_group?.trim() || undefined,
      split_hint: metadata.split_hint,
    };
    try {
      const interval = Number(videoSeconds);
      if (!Number.isFinite(interval) || interval < 0.1 || interval > 3600) {
        throw new Error('Choose a sampling interval from 0.1 to 3600 seconds.');
      }
      record(await previewVideoImport(projectId, file, interval, values));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not scan this video.');
    } finally {
      setPhase(undefined);
      input.value = '';
    }
  };

  return (
    <Dialog open={open} onOpenChange={(next) => { if (!next && !phase) onClose(); }}>
      <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto border-slate-800 bg-slate-900 text-slate-100" onEscapeKeyDown={(event) => { if (phase) event.preventDefault(); }}>
        <DialogTitle>Import dataset images</DialogTitle>
        <DialogDescription className="text-xs text-slate-300">Attach source details or a manifest, then scan the matching images. Paused imports can be resumed.</DialogDescription>
        <details className="panel text-xs">
          <summary className="cursor-pointer">Source and split details</summary>
          <fieldset className="grid sm:grid-cols-2 gap-2 mt-3" disabled={!!phase}>
            {([['source', 'Source'], ['license', 'License'], ['capture_group', 'Default capture group']] as const).map(([field, label]) => (
              <label className="grid gap-1" key={field}>{label}
                <input className="recipe-select" maxLength={field === 'capture_group' ? 100 : 500} value={metadata[field] ?? ''}
                  onChange={(event) => setMetadata({ ...metadata, [field]: event.target.value })} />
              </label>
            ))}
            <label className="grid gap-1">Default split hint
              <select className="recipe-select" value={metadata.split_hint ?? ''} onChange={(event) => {
                const value = event.target.value as IntakeMetadata['split_hint'] | '';
                setMetadata({ ...metadata, split_hint: value || undefined });
              }}>
                <option value="">Automatic</option>
                <option value="train">Training</option>
                <option value="validation">Validation</option>
                <option value="test">Test</option>
              </select>
            </label>
            <label className="grid gap-1">Version 1 JSON manifest
              <input type="file" accept=".json,application/json" onChange={(event) => setManifest(event.target.files?.[0])} />
            </label>
          </fieldset>
          <p className="mt-2 text-slate-300">Capture groups are saved with the images. Split hints are recorded in the receipt for review.</p>
        </details>
        <input hidden type="file" multiple aria-label="Folder files" ref={(input) => {
          folder.current = input;
          input?.setAttribute('webkitdirectory', '');
        }} onChange={(event) => void scan(event.currentTarget)} />
        <input hidden type="file" accept=".zip,application/zip" aria-label="ZIP archive" ref={archive}
          onChange={(event) => void scan(event.currentTarget)} />
        <input hidden type="file" multiple accept="image/jpeg,image/png,image/webp,image/bmp" aria-label="Image files" ref={media}
          onChange={(event) => void scan(event.currentTarget)} />
        <input hidden type="file" accept="video/mp4,video/quicktime,video/x-msvideo,video/webm,video/x-matroska,.mkv" aria-label="Video file" ref={video}
          onChange={(event) => void scanVideo(event.currentTarget)} />
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" disabled={!!phase} onClick={() => folder.current?.click()}>Choose folder</Button>
          <Button size="sm" variant="outline" disabled={!!phase} onClick={() => archive.current?.click()}>Choose ZIP</Button>
          <Button size="sm" variant="outline" disabled={!!phase} onClick={() => media.current?.click()}>Choose images</Button>
          <label className="flex items-center gap-2 text-xs">Sample every
            <input className="recipe-select w-20" type="number" min="0.1" max="3600" step="0.1" value={videoSeconds}
              disabled={!!phase} onChange={(event) => setVideoSeconds(event.target.value)} aria-label="Video sample interval" />
            seconds
          </label>
          <Button size="sm" variant="outline" disabled={!!phase} onClick={() => video.current?.click()}>Choose video</Button>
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
            <p role="status">{selected.remaining} ready · {selected.entries.filter((row) => row.status === 'imported').length} imported · {selected.skipped_bytes.toLocaleString()} bytes skipped</p>
            {selected.receipt && (
              <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
                <dt>Import type</dt><dd className="capitalize">{selected.receipt.kind}</dd>
                <dt>Source</dt><dd className="break-all">{selected.receipt.source ?? 'Unspecified'}</dd>
                <dt>License</dt><dd className="break-all">{selected.receipt.license ?? 'Unspecified'}</dd>
                {selected.receipt.kind === 'video' && <>
                  <dt>Sampling</dt><dd>{selected.receipt.every_seconds} seconds · {selected.receipt.frame_count} frames</dd>
                  <dt>Source SHA-256</dt><dd className="break-all">{selected.receipt.source_sha256}</dd>
                </>}
              </dl>
            )}
            <ul className="max-h-48 space-y-1 overflow-y-auto rounded border border-slate-800 p-2" aria-label="File outcomes">
              {selected.entries.map((item, index) => (
                <li key={`${item.name}-${index}`} className="grid gap-1 rounded bg-slate-950 px-2 py-1">
                  <strong className="break-all">{item.name}</strong>
                  <span className="text-slate-300">{statuses[item.status]}{item.width && ` · ${item.width} × ${item.height}`}{(item.orientation ?? 1) > 1 && ' · Orientation corrected'}{item.reason && ` · ${item.reason}`}</span>
                  {item.source_lineage && <span className="text-slate-300">{item.source_lineage.source_name} · frame {item.source_lineage.frame_index} · {item.source_lineage.timestamp_seconds.toFixed(3)} s</span>}
                  {(item.capture_group || item.split_hint) && <span className="text-slate-300 break-words">{[item.capture_group, item.split_hint].filter(Boolean).join(' · ')}</span>}
                  {item.sha256 && <code className="text-slate-400 break-all" aria-label="Source SHA-256">{item.sha256}</code>}
                </li>
              ))}
            </ul>
            <div className="flex items-center gap-2">
              {phase === 'applying'
                ? <Button size="sm" variant="outline" onClick={() => { pauseRequested.current = true; }}>Pause after current batch</Button>
                : <Button size="sm" disabled={!!phase || !selected.remaining} onClick={() => void apply()}>Import remaining files</Button>}
              <Button size="sm" variant="outline" disabled={!!phase} onClick={() => downloadJson(selected, `intake-${selected.id}.json`)}>Download receipt</Button>
            </div>
          </div>
        )}
        {phase === 'scanning' && <p role="status" className="text-xs">Scanning files…</p>}
        {error && <p role="alert" className="text-xs text-rose-300">{error}</p>}
      </DialogContent>
    </Dialog>
  );
}
