import { useEffect, useState } from 'react';
import type { MediaAsset, Project } from '@vision-studio/shared-types';
import { Button } from '@/shared/components/ui/button';
import { readAnnotationDraft } from '@/features/labeling/components/annotationDraft';
import { checkCvatRevision, connectCvatTask, openCvatJob, readCvatLink, saveCvatLink, type CvatFrame, type CvatTask } from '@/features/labeling/api/cvatApi';
import { fetchMediaAnnotations, fetchProjectMedia, saveMediaAnnotations, type AnnotationInput, type AnnotationSnapshot } from '@/features/media/api/mediaApi';

const field = 'mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-400';

function imageMatches(image: MediaAsset, frame: CvatFrame) {
  return image.width === frame.width && image.height === frame.height;
}

function shapeKey(annotation: AnnotationInput): string {
  const { x, y, w, h } = annotation.bbox;
  return JSON.stringify([
    annotation.project_class_id, annotation.annotation_type, x, y, w, h,
    annotation.annotation_type === 'polygon' ? annotation.coordinates.points : [],
  ]);
}

export function CvatTaskPanel({ project, onOpenImage }: { project: Project; onOpenImage: (id: string) => void }) {
  const [server, setServer] = useState('');
  const [token, setToken] = useState('');
  const [taskId, setTaskId] = useState('');
  const [task, setTask] = useState<CvatTask | null>(null);
  const [images, setImages] = useState<MediaAsset[]>([]);
  const [frameId, setFrameId] = useState('');
  const [mediaId, setMediaId] = useState('');
  const [mapping, setMapping] = useState<Record<number, string>>({});
  const [mode, setMode] = useState<'append' | 'replace'>('append');
  const [preview, setPreview] = useState<{ target: AnnotationSnapshot; inputs: AnnotationInput[]; count: number }>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const frame = task?.frames.find((item) => String(item.frame) === frameId);
  const validTaskId = /^[1-9][0-9]*$/.test(taskId) && Number(taskId) < 2 ** 31;
  const canConnect = !!server.trim() && !!token.trim() && validTaskId && !busy;
  const changesUnsupported = !!frame?.unsupported || !!task?.unsupported_task_items;

  useEffect(() => {
    let current = true;
    readCvatLink(project.id).then((link) => {
      if (current && link) {
        setServer(link.server);
        setTaskId(String(link.task_id));
      }
    }).catch(() => { if (current) setError('Could not read the saved CVAT task link.'); });
    return () => { current = false; };
  }, [project.id]);

  const act = async (operation: () => Promise<void>) => {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await operation();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'The CVAT operation failed.');
    } finally {
      setBusy(false);
    }
  };

  const chooseFrame = (next: CvatFrame | undefined, source = images) => {
    setFrameId(next ? String(next.frame) : '');
    const candidates = next ? source.filter((image) => image.filename === next.name && imageMatches(image, next)) : [];
    setMediaId(candidates.length === 1 ? candidates[0].id : '');
    setMode('append');
    setPreview(undefined);
  };

  const connect = () => act(async () => {
    setTask(null);
    setPreview(undefined);
    const [remote, projectImages] = await Promise.all([
      connectCvatTask(project.id, { server, token, task_id: Number(taskId) }),
      fetchProjectMedia(project.id),
    ]);
    setTask(remote);
    setImages(projectImages);
    setMapping(Object.fromEntries(remote.labels.map((label) => {
      const matches = project.classes.filter((item) => item.name.toLowerCase() === label.name.toLowerCase());
      return [label.id, matches.length === 1 ? matches[0].id : ''];
    })));
    chooseFrame(remote.frames[0], projectImages);
    await saveCvatLink(project.id, remote);
  });

  const buildPreview = () => act(async () => {
    if (!frame || !mediaId || !frame.shapes.length) return;
    setPreview(undefined);
    if (frame.shapes.some((shape) => !mapping[shape.label_id])) throw new Error('Map every label used by this frame.');
    const draft = await readAnnotationDraft(mediaId);
    if (draft) throw new Error('Save or discard the local annotation draft before previewing this image.');
    const target = await fetchMediaAnnotations(mediaId);
    const current = [...target.annotations];
    const mapped: AnnotationInput[] = frame.shapes.map(({ label_id, ...shape }) => ({
      ...shape, project_class_id: mapping[label_id], is_model_generated: false,
    }));
    const imported = mapped.map((shape) => {
      const index = current.findIndex((entry) => shapeKey(entry) === shapeKey(shape));
      if (index === -1) return shape;
      return current.splice(index, 1)[0];
    });
    const additions = imported.filter((entry) => entry.id === undefined);
    setPreview({ target, inputs: mode === 'replace' ? imported : [...target.annotations, ...additions], count: additions.length });
  });

  const apply = () => act(async () => {
    if (!task || !preview || !mediaId) return;
    setPreview(undefined);
    if (await readAnnotationDraft(mediaId)) throw new Error('A local annotation draft appeared. Resolve it before applying this import.');
    await checkCvatRevision(project.id, { server: task.server, task_id: task.task_id, token }, task.revision);
    await saveMediaAnnotations(mediaId, preview.inputs, preview.target.revision);
    setNotice('CVAT annotations imported.');
  });

  const usedLabels = new Set(frame?.shapes.map((shape) => shape.label_id));
  return (
    <section aria-labelledby="cvat-title" className="space-y-4 rounded-lg border border-slate-800 bg-slate-900 p-5 text-xs text-slate-300">
      <h3 id="cvat-title" className="text-base font-semibold text-slate-100">CVAT Community</h3>
      <form className="space-y-2" onSubmit={(event) => { event.preventDefault(); if (canConnect) void connect(); }}>
        <fieldset className="space-y-2" disabled={busy}>
          <label className="block">CVAT server
            <input className={field} type="url" value={server} required onChange={(event) => { setServer(event.target.value); setTask(null); }} />
          </label>
          <div className="grid grid-cols-[1fr_6rem] gap-2">
            <label className="block">Personal access token
              <input className={field} type="password" autoComplete="off" value={token} required onChange={(event) => { setToken(event.target.value); setTask(null); }} />
            </label>
            <label className="block">Task ID
              <input className={field} inputMode="numeric" value={taskId} required onChange={(event) => { setTaskId(event.target.value); setTask(null); }} />
            </label>
          </div>
          <Button type="submit" size="sm" variant="outline" disabled={!canConnect}>{busy && !task ? 'Connecting…' : 'Connect or resume task'}</Button>
        </fieldset>
      </form>
      {task && (
        <fieldset disabled={busy} className="space-y-3 border-t border-slate-800 pt-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="font-medium">{task.name} · {task.account} · CVAT {task.server_version}</p>
            {task.jobs.map((job) => <Button key={job.id} size="sm" variant="ghost" onClick={() => void act(() => openCvatJob(task, job.id))}>Open job {job.id}</Button>)}
          </div>
          <label className="block">CVAT frame
            <select className={field} value={frameId} onChange={(event) => chooseFrame(task.frames.find((item) => String(item.frame) === event.target.value))}>
              {task.frames.map((item) => <option key={item.frame} value={item.frame}>{item.name} · {item.frame}</option>)}
            </select>
          </label>
          {frame && <>
            <label className="block">Workspace image
              <select className={field} value={mediaId} onChange={(event) => { setMediaId(event.target.value); setPreview(undefined); }}>
                <option value="">Choose an image with matching dimensions</option>
                {images.filter((image) => imageMatches(image, frame)).map((image) => <option key={image.id} value={image.id}>{image.filename}</option>)}
              </select>
            </label>
            {task.labels.filter((label) => usedLabels.has(label.id)).map((label) => (
              <label key={label.id} className="block">Map CVAT label {label.name}
                <select className={field} value={mapping[label.id]} onChange={(event) => {
                  setMapping({ ...mapping, [label.id]: event.target.value });
                  setPreview(undefined);
                }}>
                  <option value="">Choose a workspace label</option>
                  {project.classes.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
                </select>
              </label>
            ))}
            {changesUnsupported && <p className="text-amber-300">This task contains shapes, tags, or tracks outside box and polygon import. You can add the supported shapes.</p>}
            <label className="block">Import mode
              <select className={field} value={mode} onChange={(event) => { setMode(event.target.value === 'replace' ? 'replace' : 'append'); setPreview(undefined); }}>
                <option value="append">Add missing shapes</option>
                <option value="replace" disabled={changesUnsupported}>Replace committed annotations</option>
              </select>
            </label>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="outline" disabled={!mediaId || !frame.shapes.length} onClick={() => void buildPreview()}>Preview frame import</Button>
              {mediaId && <Button size="sm" variant="ghost" onClick={() => onOpenImage(mediaId)}>Open workspace image</Button>}
            </div>
          </>}
          {preview && (
            <div className="space-y-2 rounded border border-amber-500/40 p-3">
              <p>{preview.target.annotations.length} committed annotations · {preview.count} new shapes · {preview.inputs.length} after import</p>
              <Button size="sm" onClick={() => void apply()}>Apply frame import</Button>
            </div>
          )}
        </fieldset>
      )}
      {error && <p role="alert" className="text-rose-300">{error}</p>}
      {notice && <p role="status" className="text-emerald-300">{notice}</p>}
    </section>
  );
}
