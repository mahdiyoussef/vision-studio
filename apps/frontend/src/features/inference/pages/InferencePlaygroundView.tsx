import { useEffect, useRef, useState } from 'react';
import type { MediaAsset } from '@vision-studio/shared-types';
import { fetchModels, inferStoredMedia, inferUpload, sendToLabeling } from '@/services/studioApi';
import type { InferenceResult, ModelVersion } from '@/services/studioApi';
import { fetchProjectMedia, getMediaFileUrl } from '@/features/media/api/mediaApi';
import { Button } from '@/shared/components/ui/button';
import { WorkspaceHeading } from '@/shared/components/WorkspaceHeading';
import { PredictionOverlay } from '@/features/inference/components/PredictionOverlay';
import { InferenceJobsPanel } from '@/features/inference/components/InferenceJobsPanel';
import { ScanLine, Send } from 'lucide-react';

export function InferencePlaygroundView({ projectId }: { projectId?: string }) {
  return (
    <div className="workspace-page">
      <WorkspaceHeading title="Inference" description="Run a model on an image and inspect its predictions at the confidence threshold you choose." />
      {projectId ? <InferenceProject key={projectId} projectId={projectId} /> : <p className="panel text-slate-300">Open a project to run image predictions.</p>}
    </div>
  );
}

function InferenceProject({ projectId }: { projectId: string }) {
  const [models, setModels] = useState<ModelVersion[]>([]);
  const [modelId, setModelId] = useState('');
  const [comparisonId, setComparisonId] = useState('');
  const [jobsOpen, setJobsOpen] = useState(false);
  const [media, setMedia] = useState<MediaAsset[]>([]);
  const [mediaId, setMediaId] = useState('');
  const [demo, setDemo] = useState(false);
  const [result, setResult] = useState<{ output: InferenceResult; mediaId?: string; name: string; imageUrl?: string; comparison?: InferenceResult; comparisonError?: string }>();
  const [conf, setConf] = useState(0.3);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const fileRef = useRef<HTMLInputElement>(null);
  const pending = useRef(false);
  const uploadUrl = useRef<string>();

  const releaseUploadUrl = () => {
    if (uploadUrl.current) URL.revokeObjectURL(uploadUrl.current);
    uploadUrl.current = undefined;
  };
  useEffect(() => releaseUploadUrl, []);

  useEffect(() => {
    let active = true;
    Promise.all([fetchModels(projectId), fetchProjectMedia(projectId)])
      .then(([nextModels, nextMedia]) => {
        if (active) {
          setModels(nextModels);
          setMedia(nextMedia);
        }
      })
      .catch((reason: unknown) => { if (active) setError(message(reason)); });
    return () => { active = false; };
  }, [projectId]);

  function clearResult() {
    releaseUploadUrl();
    setResult(undefined);
    setError('');
    setNotice('');
  }

  async function run(name: string, predict: (model?: string) => Promise<InferenceResult>, sourceId?: string, sourceFile?: File) {
    if (pending.current) return;
    pending.current = true;
    clearResult();
    if (sourceFile && typeof URL.createObjectURL === 'function') uploadUrl.current = URL.createObjectURL(sourceFile);
    const imageUrl = sourceId ? getMediaFileUrl(sourceId) : uploadUrl.current;
    setBusy(true);
    try {
      const primary = await predict(modelId || undefined);
      const next = { output: primary, mediaId: sourceId, name, imageUrl };
      if (comparisonId && !demo) {
        try {
          setResult({ ...next, comparison: await predict(comparisonId) });
        } catch (reason) {
          setResult({ ...next, comparisonError: message(reason) });
        }
      } else {
        setResult(next);
      }
    } catch (reason) {
      releaseUploadUrl();
      setError(message(reason));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  async function savePredictions() {
    if (pending.current || !result?.mediaId || result.output.execution_mode !== 'real' || !result.output.labeling_receipt) return;
    pending.current = true;
    setBusy(true);
    setError('');
    try {
      await sendToLabeling(result.mediaId, result.output.detections, conf, result.output.labeling_receipt);
      setNotice('Predictions saved as pre-labels for review.');
    } catch (reason) {
      setError(message(reason));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  const selected = media.find((image) => image.id === mediaId);
  const visible = result?.output.detections.filter((detection) => detection.confidence >= conf) ?? [];
  const canSend = result?.mediaId && result.output.execution_mode === 'real' &&
    result.output.labeling_receipt && visible.some((detection) => detection.class_id);

  return (
    <div className="space-y-4">
      <div className="panel inference-tools">
        <select aria-label="Model" value={modelId} disabled={busy || demo} onChange={(event) => { setModelId(event.target.value); if (event.target.value === comparisonId) setComparisonId(''); clearResult(); }}
          className="bg-slate-950 border border-slate-800 text-xs h-8 rounded px-2 text-slate-200" data-testid="select-infer-model">
          <option value="">Auto (Production or latest real run)</option>
          {models.map((model) => <option key={model.id} value={model.id}>v{model.version} {model.stage || 'Registered'}</option>)}
        </select>
        {!demo && models.length > 0 && (
          <select aria-label="Comparison model" value={comparisonId} disabled={busy} onChange={(event) => { setComparisonId(event.target.value); clearResult(); }}
            className="h-8 rounded border border-slate-800 bg-slate-950 px-2 text-xs text-slate-200">
            <option value="">Compare with a model</option>
            {models.filter((model) => model.id !== modelId).map((model) => (
              <option key={model.id} value={model.id}>v{model.version} {model.stage || 'Registered'}</option>
            ))}
          </select>
        )}
        <select aria-label="Stored image" value={mediaId} disabled={busy} onChange={(event) => { setMediaId(event.target.value); clearResult(); }}
          className="bg-slate-950 border border-slate-800 text-xs h-8 rounded px-2 text-slate-200" data-testid="select-infer-media">
          <option value="">Choose a stored image</option>
          {media.map((image) => <option key={image.id} value={image.id}>{image.filename}</option>)}
        </select>
        <label className="inline-flex items-center gap-2 text-xs text-slate-200">
          <input type="checkbox" checked={demo} disabled={busy} onChange={(event) => { setDemo(event.target.checked); clearResult(); }} /> Demo predictions
        </label>
        <Button size="sm" disabled={busy || !selected}
          onClick={() => selected && void run(selected.filename, (model) => inferStoredMedia(selected.id, model, demo), selected.id)}
          data-testid="btn-infer-stored">Run on image</Button>
        <Button size="sm" variant="outline" disabled={busy} onClick={() => fileRef.current?.click()} data-testid="btn-infer-upload">Upload image…</Button>
        <input ref={fileRef} type="file" aria-label="Upload inference image" accept="image/*" className="hidden"
          onChange={(event) => {
            const file = event.target.files?.[0];
            event.target.value = '';
            if (file) void run(file.name, (model) => inferUpload(projectId, file, model, demo), undefined, file);
          }} />
        <label className="flex items-center gap-2 text-xs text-slate-300">
          Minimum confidence {conf.toFixed(2)}
          <input type="range" min={0.05} max={0.9} step={0.05} value={conf} disabled={busy}
            onChange={(event) => { setConf(Number(event.target.value)); setNotice(''); }} className="w-24" />
        </label>
      </div>
      {error && <p role="alert" className="text-sm text-rose-300">{error}</p>}
      {notice && <p role="status" className="text-sm text-emerald-300">{notice}</p>}
      {result ? (
        <div className="panel space-y-3">
          <p className="text-sm text-slate-200">{result.name} · {result.output.execution_mode === 'demo' ? 'Simulated predictions · Preview only' : 'Real model predictions'}</p>
          <p className="text-xs text-slate-400">
            {visible.length}/{result.output.detections.length} shown
            {result.output.execution_mode === 'real' && ` · ${result.output.latency_ms.toFixed(0)} ms`}
          </p>
          {result.imageUrl && (
            <div className={`grid gap-3 ${result.comparison ? 'md:grid-cols-2' : ''}`}>
              <PredictionOverlay key={`primary:${result.imageUrl}`} source={result.imageUrl}
                filename={result.name} detections={visible} label="Primary predictions" />
              {result.comparison && (
                <PredictionOverlay key={`comparison:${result.imageUrl}`} source={result.imageUrl}
                  filename={result.name} label={`Comparison predictions · ${result.comparison.latency_ms.toFixed(0)} ms`}
                  detections={result.comparison.detections.filter((item) => item.confidence >= conf)} />
              )}
            </div>
          )}
          {result.comparisonError && <p role="status" className="text-xs text-amber-300">Comparison failed. {result.comparisonError}</p>}
          {visible.map((detection, index) => (
            <div key={index} className="flex justify-between text-xs p-2 rounded border border-slate-800 bg-slate-950">
              <span>{detection.class_name}</span>
              <span className="font-mono text-slate-400">
                x {detection.bbox.x.toFixed(0)} · y {detection.bbox.y.toFixed(0)} · {detection.bbox.w.toFixed(0)} × {detection.bbox.h.toFixed(0)} · confidence {detection.confidence.toFixed(2)}
              </span>
            </div>
          ))}
          {canSend && <Button size="sm" disabled={busy || Boolean(notice)} onClick={savePredictions} data-testid="btn-send-to-labeling">
            <Send className="h-3.5 w-3.5 mr-1" /> Send to labeling
          </Button>}
        </div>
      ) : (
        <section className="panel space-y-3" aria-label="Image analysis">
          <h2 className="panel-title">Image analysis</h2>
          {selected ? (
            <div className="inference-frame canvas-well">
              <PredictionOverlay key={selected.id} source={getMediaFileUrl(selected.id)}
                filename={selected.filename} detections={[]} label="Source image" />
            </div>
          ) : (
            <div className="inspection-empty canvas-well">
              <ScanLine size={30} aria-hidden="true" />
              <p>Choose a stored image or upload one to inspect.</p>
            </div>
          )}
          {busy && <p role="status" className="text-sm text-slate-300">Running inference…</p>}
        </section>
      )}
      <Button size="sm" variant="outline" aria-expanded={jobsOpen} onClick={() => setJobsOpen(!jobsOpen)}>
        {jobsOpen ? 'Hide inference jobs' : 'Open inference jobs'}
      </Button>
      {jobsOpen && <InferenceJobsPanel projectId={projectId} models={models} media={media} />}
    </div>
  );
}

function message(reason: unknown) {
  return reason instanceof Error ? reason.message : 'Inference could not be completed.';
}
