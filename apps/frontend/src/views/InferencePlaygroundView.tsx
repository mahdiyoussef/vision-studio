import React, { useEffect, useRef, useState } from 'react';
import { Detection, fetchModels, ModelVersion, inferStoredMedia, inferUpload, sendToLabeling } from '@/api/studioApi';
import { fetchProjectMedia } from '@/api/mediaApi';
import { Button } from '@/components/ui/button';
import { Eye, Send } from 'lucide-react';

export const InferencePlaygroundView: React.FC<{ projectId?: string }> = ({ projectId }) => {
  const [models, setModels] = useState<ModelVersion[]>([]);
  const [modelId, setModelId] = useState('');
  const [media, setMedia] = useState<any[]>([]);
  const [mediaId, setMediaId] = useState('');
  const [dets, setDets] = useState<Detection[]>([]);
  const [conf, setConf] = useState(0.3);
  const [latency, setLatency] = useState(0);
  const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!projectId) return;
    fetchModels(projectId).then((m) => { setModels(m); const prod = m.find((x) => x.stage === 'Production'); if (prod) setModelId(prod.id); else if (m[0]) setModelId(m[0].id); }).catch(console.error);
    fetchProjectMedia(projectId).then(setMedia).catch(console.error);
  }, [projectId]);

  const runStored = async () => {
    if (!mediaId) return;
    setBusy(true);
    try {
      const r = await inferStoredMedia(mediaId, modelId || undefined);
      setDets(r.detections); setLatency(r.latency_ms);
    } catch (e: any) { alert(e.message); } finally { setBusy(false); }
  };
  const runUpload = async (f: File) => {
    if (!projectId) return;
    setBusy(true);
    try {
      const r = await inferUpload(projectId, f, modelId || undefined);
      setDets(r.detections); setLatency(r.latency_ms);
    } catch (e: any) { alert(e.message); } finally { setBusy(false); }
  };
  const visible = dets.filter((d) => d.confidence >= conf);

  return (
    <div className="p-6 space-y-4 max-w-6xl mx-auto">
      <h2 className="text-xl font-bold text-slate-100 flex items-center gap-2"><Eye className="h-5 w-5 text-emerald-400" /> Inference Playground</h2>
      {!projectId && <p className="text-xs text-slate-500">Select a project first.</p>}
      {projectId && (
        <>
          <div className="flex flex-wrap gap-2 items-center p-3 bg-slate-900/70 border border-slate-800 rounded-xl">
            <select value={modelId} onChange={(e) => setModelId(e.target.value)} className="bg-slate-950 border border-slate-800 text-xs h-8 rounded px-2 text-slate-200" data-testid="select-infer-model">
              <option value="">Auto (Production → latest)</option>
              {models.map((m) => <option key={m.id} value={m.id}>v{m.version} {m.stage || 'unregistered'} · {m.training_run_id.slice(0, 8)}</option>)}
            </select>
            <select value={mediaId} onChange={(e) => setMediaId(e.target.value)} className="bg-slate-950 border border-slate-800 text-xs h-8 rounded px-2 text-slate-200" data-testid="select-infer-media">
              <option value="">— stored image —</option>
              {media.map((m) => <option key={m.id} value={m.id}>{m.filename}</option>)}
            </select>
            <Button size="sm" onClick={runStored} disabled={busy || !mediaId} className="bg-emerald-600 text-white text-xs" data-testid="btn-infer-stored">Run on image</Button>
            <Button size="sm" onClick={() => fileRef.current?.click()} className="bg-slate-800 text-xs border border-slate-700" data-testid="btn-infer-upload">Upload…</Button>
            <input ref={fileRef} type="file" accept="image/*" className="hidden" onChange={(e) => e.target.files?.[0] && runUpload(e.target.files[0])} />
            <label className="text-[11px] text-slate-300 ml-2">conf ≥ {conf.toFixed(2)}</label>
            <input type="range" min={0.05} max={0.9} step={0.05} value={conf} onChange={(e) => setConf(parseFloat(e.target.value))} className="w-24" />
            <span className="text-[11px] font-mono text-slate-400">{latency.toFixed(0)}ms · {visible.length}/{dets.length} shown</span>
          </div>
          <div className="p-4 bg-slate-900/70 border border-slate-800 rounded-xl space-y-2">
            {visible.length === 0 && <p className="text-xs text-slate-500">No detections yet — run inference to see boxes (client-side confidence filter, no refetch).</p>}
            {visible.map((d, i) => (
              <div key={i} className="flex items-center justify-between text-xs p-2 rounded border border-slate-800 bg-slate-950">
                <span className="text-slate-200 font-semibold">{d.class_name}</span>
                <span className="font-mono text-slate-400">x:{d.bbox.x.toFixed(0)} y:{d.bbox.y.toFixed(0)} w:{d.bbox.w.toFixed(0)} h:{d.bbox.h.toFixed(0)} · conf {d.confidence.toFixed(2)}</span>
              </div>
            ))}
            {mediaId && visible.length > 0 && (
              <Button size="sm" className="bg-violet-600 text-white text-xs" onClick={async () => { await sendToLabeling(mediaId, visible, conf); alert('Sent to labeling as pre-labels (dashed, unverified).'); }} data-testid="btn-send-to-labeling">
                <Send className="h-3.5 w-3.5 mr-1" /> Send to labeling
              </Button>
            )}
          </div>
        </>
      )}
    </div>
  );
};
