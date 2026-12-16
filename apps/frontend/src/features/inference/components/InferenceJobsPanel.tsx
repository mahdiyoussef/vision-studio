import { useEffect, useRef, useState } from 'react';
import type { MediaAsset } from '@vision-studio/shared-types';
import { listCameras, type CameraModel, type ModelVersion } from '@/services/studioApi';
import {
  advanceInferenceJob, createCameraJob, createImageJob, createVideoJob, getInferenceJob, inferenceFrameUrl,
  listInferenceJobs, type InferenceJob, type InferenceJobSummary,
} from '@/features/inference/api/inferenceJobsApi';
import { Button } from '@/shared/components/ui/button';
import { PredictionOverlay } from './PredictionOverlay';

const control = 'rounded border border-slate-700 bg-slate-950 p-2 text-xs text-slate-100';

export function InferenceJobsPanel({ projectId, models, media }: {
  projectId: string; models: ModelVersion[]; media: MediaAsset[];
}) {
  const [jobs, setJobs] = useState<InferenceJobSummary[]>([]);
  const [job, setJob] = useState<InferenceJob>();
  const [source, setSource] = useState<InferenceJob['source']>('images');
  const [mediaIds, setMediaIds] = useState<string[]>([]);
  const [variant, setVariant] = useState('');
  const [demo, setDemo] = useState(false);
  const [video, setVideo] = useState<File>();
  const [seconds, setSeconds] = useState('1');
  const [cameras, setCameras] = useState<CameraModel[]>([]);
  const [cameraId, setCameraId] = useState('');
  const [frames, setFrames] = useState('10');
  const [error, setError] = useState('');
  const [cameraError, setCameraError] = useState('');
  const [phase, setPhase] = useState<'loading' | 'running'>();
  const [resultIndex, setResultIndex] = useState<number>();
  const [filter, setFilter] = useState('');
  const controller = useRef<AbortController | null>(null);
  const active = useRef(false);
  const locked = useRef(false);

  useEffect(() => {
    active.current = true;
    listInferenceJobs(projectId).then((rows) => {
      if (active.current) setJobs((previous) => [...previous, ...rows.filter((row) => !previous.some((job) => job.id === row.id))]);
    }).catch((cause: unknown) => { if (active.current) reportError(cause); });
    return () => {
      active.current = false;
      controller.current?.abort();
    };
  }, [projectId]);

  useEffect(() => {
    if (source !== 'camera') return;
    let current = true;
    setCameraError('');
    listCameras(projectId).then((rows) => { if (current) setCameras(rows); }).catch((cause: unknown) => {
      if (current) setCameraError(cause instanceof Error ? cause.message : 'Could not list configured cameras.');
    });
    return () => { current = false; };
  }, [projectId, source]);

  function reportError(cause: unknown) {
    setError(cause instanceof Error ? cause.message : 'Could not update the inference job.');
  }

  function record(next: InferenceJob) {
    setJob(next);
    const { results: _results, ...summary } = next;
    setJobs((previous) => previous.some((row) => row.id === next.id)
      ? previous.map((row) => row.id === next.id ? summary : row) : [summary, ...previous]);
  }

  async function load(action: () => Promise<InferenceJob>) {
    if (locked.current) return;
    locked.current = true;
    setError('');
    setPhase('loading');
    try {
      const next = await action();
      if (active.current) {
        record(next);
        setResultIndex(undefined);
      }
    } catch (cause) {
      if (active.current) reportError(cause);
    } finally {
      locked.current = false;
      if (active.current) setPhase(undefined);
    }
  }

  function create() {
    const model = { model_version_id: variant && !demo ? variant : undefined, demo_mode: demo };
    if (source === 'images') return load(() => createImageJob(projectId, { ...model, media_ids: mediaIds }));
    if (source === 'video' && video) return load(() => createVideoJob(projectId, video, Number(seconds), model));
    if (source === 'camera') return load(() => createCameraJob(projectId, { ...model, camera_id: cameraId, frames: Number(frames) }));
    return undefined;
  }

  async function run() {
    if (!job || locked.current) return;
    locked.current = true;
    setError('');
    setPhase('running');
    const pause = new AbortController();
    controller.current = pause;
    try {
      let current = job;
      while (!pause.signal.aborted && current.cursor < current.total) {
        const next = await advanceInferenceJob(projectId, current.id, current.cursor);
        if (active.current) record(next);
        if (next.cursor <= current.cursor) throw new Error('The job made no progress. Reload it and try again.');
        current = next;
      }
    } catch (cause) {
      if (active.current) reportError(cause);
    } finally {
      controller.current = null;
      locked.current = false;
      if (active.current) setPhase(undefined);
    }
  }

  const selectedResult = job?.results[resultIndex ?? (job.results.length - 1)];
  const preview = job && selectedResult?.has_frame ? inferenceFrameUrl(projectId, job.id, selectedResult.index) : undefined;
  const selectedIds = new Set(mediaIds);
  const visibleMedia = media.filter((asset) => asset.filename.toLowerCase().includes(filter.toLowerCase()));

  return (
    <section aria-label="Resumable inference jobs" className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/70 p-4">
      <h3 className="text-base font-semibold text-slate-100">Resumable inference jobs</h3>
      <div className="grid gap-3 border-b border-slate-800 pb-3 sm:grid-cols-2">
        <form className="space-y-2" onSubmit={(event) => { event.preventDefault(); void create(); }}>
          <fieldset disabled={!!phase} className="space-y-2">
            <label className="grid gap-1 text-xs text-slate-300">Job source
              <select className={control} value={source} onChange={(event) => setSource(event.target.value as InferenceJob['source'])}>
                <option value="images">Stored images</option>
                <option value="video">Video file</option>
                <option value="camera">Configured camera stream</option>
              </select>
            </label>
            <label className="grid gap-1 text-xs text-slate-300">Job model
              <select className={control} value={variant} disabled={demo} onChange={(event) => setVariant(event.target.value)}>
                <option value="">Auto (Production or latest real run)</option>
                {models.map((model) => <option key={model.id} value={model.id}>v{model.version} {model.stage ?? 'Registered'}</option>)}
              </select>
            </label>
            <label className="flex items-center gap-2 text-xs text-slate-300">
              <input type="checkbox" checked={demo} onChange={(event) => setDemo(event.target.checked)} /> Simulate job predictions
            </label>
            {source === 'images' && <fieldset className="space-y-2">
              <legend className="text-xs text-slate-300">Project images · {mediaIds.length} selected</legend>
              <input aria-label="Filter job images" className={`${control} w-full`} value={filter} onChange={(event) => setFilter(event.target.value)} />
              <div className="max-h-36 space-y-1 overflow-y-auto rounded border border-slate-800 p-2">
                {visibleMedia.map((asset) => <label key={asset.id} className="flex items-center gap-2 text-xs text-slate-100">
                  <input type="checkbox" checked={selectedIds.has(asset.id)} disabled={!selectedIds.has(asset.id) && mediaIds.length >= 250} onChange={(event) => {
                    const checked = event.target.checked;
                    setMediaIds((ids) => checked ? [...ids, asset.id] : ids.filter((id) => id !== asset.id));
                  }} /> {asset.filename}
                </label>)}
                {!visibleMedia.length && <p className="text-xs text-slate-400">No matching project images.</p>}
              </div>
            </fieldset>}
            {source === 'video' && <div className="space-y-2">
              <label className="grid gap-1 text-xs text-slate-300">Video file
                <input className={control} type="file" accept="video/*,.mkv" required onChange={(event) => setVideo(event.target.files?.[0])} />
              </label>
              <label className="grid gap-1 text-xs text-slate-300">Sample every (seconds)
                <input className={control} type="number" min="0.1" max="3600" step="0.1" value={seconds} required onChange={(event) => setSeconds(event.target.value)} />
              </label>
            </div>}
            {source === 'camera' && <div className="space-y-2">
              <label className="grid gap-1 text-xs text-slate-300">Camera stream
                <select className={control} value={cameraId} required onChange={(event) => setCameraId(event.target.value)}>
                  <option value="">Choose a configured camera</option>
                  {cameras.map((camera) => <option key={camera.id} value={camera.id}>{camera.name}</option>)}
                </select>
              </label>
              <label className="grid gap-1 text-xs text-slate-300">Number of captures
                <input className={control} type="number" min="1" max="30" value={frames} required onChange={(event) => setFrames(event.target.value)} />
              </label>
              <p className="text-xs text-slate-400">Resuming keeps saved captures and samples the current live stream.</p>
              {cameraError && <p role="alert" className="text-xs text-rose-300">{cameraError}</p>}
            </div>}
            <Button type="submit" size="sm" disabled={source === 'images' && !mediaIds.length}>Create inference job</Button>
          </fieldset>
        </form>
        <div className="space-y-3">
          <label className="grid gap-1 text-xs text-slate-300">Saved inference job
            <select className={control} value={job?.id ?? ''} disabled={!!phase} onChange={(event) => {
              const id = event.target.value;
              if (id) void load(() => getInferenceJob(projectId, id));
              else setJob(undefined);
            }}>
              <option value="">Choose a saved job</option>
              {jobs.map((row) => <option key={row.id} value={row.id}>{row.name} · {row.cursor}/{row.total} · {row.execution_mode}</option>)}
            </select>
          </label>
          {job && <div className="space-y-2">
            <p className="text-sm font-medium text-slate-100">{job.name} · {job.execution_mode === 'demo' ? 'Simulated predictions' : 'Real model'}</p>
            <p role="status" className="text-xs text-slate-300">{job.cursor} of {job.total} processed{job.cursor === job.total ? ' · Finished' : ''}</p>
            <progress aria-label="Inference progress" className="w-full" value={job.cursor} max={job.total} />
            {phase === 'running'
              ? <Button size="sm" variant="outline" onClick={() => controller.current?.abort()}>Pause after current item</Button>
              : <Button size="sm" disabled={!!phase || job.cursor >= job.total} onClick={() => void run()}>
                {job.cursor ? 'Resume inference job' : 'Start inference job'}
              </Button>}
          </div>}
          {phase === 'loading' && <p role="status" className="text-xs text-slate-300">Loading inference job…</p>}
          {error && <p role="alert" className="text-xs text-rose-300">{error}</p>}
        </div>
      </div>
      {job && selectedResult && <section aria-label="Saved predictions" className="space-y-2">
        <label className="grid max-w-md gap-1 text-xs text-slate-300">Processed item
          <select className={control} value={selectedResult.index} onChange={(event) => setResultIndex(Number(event.target.value))}>
            {job.results.map((row) => <option key={row.index} value={row.index}>
              {row.name}{row.timestamp_seconds !== undefined ? ` · ${row.timestamp_seconds.toFixed(2)} s` : ''}{row.error ? ' · Error' : ''}
            </option>)}
          </select>
        </label>
        {selectedResult.error ? <p className="text-xs text-amber-300">{selectedResult.error}</p> : (
          <p className="text-xs text-slate-300">
            {selectedResult.detections?.length ?? 0} detections{job.execution_mode === 'real' ? ` · ${selectedResult.latency_ms?.toFixed(1)} ms` : ''}
            {selectedResult.captured_at && ` · Captured ${new Date(selectedResult.captured_at).toLocaleTimeString()}`}
          </p>
        )}
        {preview && !selectedResult.error && <PredictionOverlay key={preview} source={preview} filename={selectedResult.name}
          label="Saved prediction overlay" detections={selectedResult.detections ?? []} />}
      </section>}
    </section>
  );
}
