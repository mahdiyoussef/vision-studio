import React, { useEffect, useState } from 'react';
import { compareRuns, fetchBenchmarks, fetchModels, registerModel, runBenchmark, updateModelStage, fetchModelUsage, createApiKey, ModelVersion, reRunFromSnapshot } from '@/api/studioApi';
import { fetchTrainingRuns } from '@/api/trainingApi';
import { Button } from '@/components/ui/button';
import { DatasetVersions } from '@/components/datasets/DatasetVersions';
import { DatasetHealth } from '@/components/health/DatasetHealth';
import { ConfusionMatrixModal } from '@/components/training/ConfusionMatrixModal';
import { ExplainabilityModal } from '@/components/training/ExplainabilityModal';
import { EdgeExportModal } from '@/components/training/EdgeExportModal';
import { BarChart3, GitCompare, Package, Rocket, KeyRound, Table, RotateCcw, Sparkles, Cpu } from 'lucide-react';

export const MLOpsView: React.FC<{ projectId?: string }> = ({ projectId }) => {
  const [runs, setRuns] = useState<any[]>([]);
  const [sel, setSel] = useState<string[]>([]);
  const [cmp, setCmp] = useState<any>(null);
  const [models, setModels] = useState<ModelVersion[]>([]);
  const [benches, setBenches] = useState<any[]>([]);
  const [usage, setUsage] = useState<any>(null);
  const [apiKey, setApiKey] = useState('');
  const [viewingMatrixRun, setViewingMatrixRun] = useState<any | null>(null);
  const [explainingModelId, setExplainingModelId] = useState<string | null>(null);
  const [edgeExportModelId, setEdgeExportModelId] = useState<string | null>(null);

  const load = async () => {
    if (!projectId) return;
    try {
      setRuns(await fetchTrainingRuns(projectId));
      setModels(await fetchModels(projectId));
      setBenches(await fetchBenchmarks(projectId));
    } catch (e) { console.error(e); }
  };
  useEffect(() => { load(); }, [projectId]);

  const toggle = (id: string) => setSel((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id].slice(-4)));
  const doCompare = async () => { if (sel.length >= 2) setCmp(await compareRuns(sel)); };
  const doRegister = async (runId: string) => { if (!projectId) return; await registerModel(projectId, runId); await load(); };
  const doStage = async (mid: string, stage: string | null) => { await updateModelStage(mid, stage); await load(); };
  const doBench = async (mid?: string) => { if (!projectId) return; await runBenchmark(projectId, ['onnx', 'openvino'], mid); await load(); };
  const doReplay = async (runId: string) => {
    if (!confirm('Re-run identical experiment from snapshot?')) return;
    try {
      await reRunFromSnapshot(runId);
      alert('Experiment replay queued!');
      await load();
    } catch (err: any) {
      alert(err.message || 'Replay failed');
    }
  };

  if (!projectId) return <div className="p-6 text-xs text-slate-500">Select a project to explore experiments.</div>;

  return (
    <div className="p-6 space-y-4 max-w-7xl mx-auto">
      <h2 className="text-xl font-bold text-slate-100 flex items-center gap-2"><BarChart3 className="h-5 w-5 text-blue-400" /> MLOps & Experiment Explorer</h2>
      <div className="grid grid-cols-12 gap-4">
        <div className="col-span-4 space-y-4">
          <DatasetVersions projectId={projectId} />
          <DatasetHealth projectId={projectId} />
        </div>
        <div className="col-span-8 space-y-4">
          <div className="p-4 bg-slate-900/70 border border-slate-800 rounded-xl space-y-2">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200 flex items-center gap-2"><GitCompare className="h-4 w-4" /> Compare runs ({runs.length})</h3>
            <div className="space-y-1 max-h-36 overflow-y-auto">
              {runs.map((r) => (
                <label key={r.id} className="flex items-center gap-2 text-xs p-1.5 rounded border border-slate-800 bg-slate-950/40 cursor-pointer">
                  <input type="checkbox" checked={sel.includes(r.id)} onChange={() => toggle(r.id)} />
                  <span className="text-slate-200 font-semibold">{r.name}</span>
                  <span className="font-mono text-slate-500">{r.model_variant}</span>
                  <span className="ml-auto font-mono text-slate-400">mAP50 {(r.metrics_history?.slice(-1)[0]?.map50 ?? 0).toFixed(3)}</span>
                  <div className="flex items-center gap-1">
                    <Button
                      size="sm"
                      variant="outline"
                      className="h-6 text-[10px] text-blue-400 border-blue-500/30 hover:bg-blue-500/10"
                      onClick={(e) => { e.preventDefault(); setViewingMatrixRun(r); }}
                      title="View Confusion Matrix and PR Curve (F6)"
                    >
                      <Table className="h-2.5 w-2.5 mr-0.5" /> Matrix
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      className="h-6 text-[10px] text-emerald-400 border-emerald-500/30 hover:bg-emerald-500/10"
                      onClick={(e) => { e.preventDefault(); doReplay(r.id); }}
                      title="Re-run identical experiment from snapshot (F10)"
                    >
                      <RotateCcw className="h-2.5 w-2.5 mr-0.5" /> Replay
                    </Button>
                    <Button size="sm" className="h-6 text-[10px]" onClick={(e) => { e.preventDefault(); doRegister(r.id); }}>Register</Button>
                  </div>
                </label>
              ))}
            </div>
            <Button size="sm" onClick={doCompare} disabled={sel.length < 2} className="bg-blue-600 text-white text-xs" data-testid="btn-compare">Compare {sel.length} runs</Button>
            {cmp && (
              <div className="overflow-x-auto">
                <table className="text-[11px] w-full border-collapse">
                  <thead><tr><th className="text-left p-1 text-slate-400">param</th>{cmp.runs.map((r: any) => <th key={r.id} className="p-1 text-slate-200">{r.name}</th>)}</tr></thead>
                  <tbody>
                    {cmp.param_keys.map((k: string) => {
                      const vals = cmp.runs.map((r: any) => JSON.stringify(r.params?.[k] ?? '—'));
                      const diff = new Set(vals).size > 1;
                      return <tr key={k} className={diff ? 'bg-blue-600/10' : ''}><td className="p-1 font-mono text-slate-400">{k}</td>{vals.map((v: string, i: number) => <td key={i} className="p-1 font-mono text-slate-200">{v}</td>)}</tr>;
                    })}
                    {cmp.metric_keys.map((k: string) => (
                      <tr key={k}><td className="p-1 font-mono text-emerald-400/80">{k}</td>{cmp.runs.map((r: any) => <td key={r.id} className="p-1 font-mono text-slate-100">{JSON.stringify(r.final_metrics?.[k] ?? '—')}</td>)}</tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="p-4 bg-slate-900/70 border border-slate-800 rounded-xl space-y-2">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200 flex items-center gap-2"><Package className="h-4 w-4" /> Model Registry ({models.length})</h3>
            {models.map((m) => (
              <div key={m.id} className="flex items-center gap-2 text-xs p-2 rounded border border-slate-800 bg-slate-950/40">
                <span className="font-bold text-slate-100">v{m.version}</span>
                <span className={`px-1.5 py-0.5 rounded border text-[10px] ${m.stage === 'Production' ? 'text-emerald-400 border-emerald-500/40' : m.stage === 'Staging' ? 'text-amber-400 border-amber-500/40' : 'text-slate-400 border-slate-700'}`}>{m.stage || 'unregistered'}</span>
                <span className="font-mono text-slate-500">{m.training_run_id.slice(0, 8)}</span>
                <span className="ml-auto flex gap-1">
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-6 text-[10px] text-indigo-400 border-indigo-500/30 hover:bg-indigo-500/10"
                    onClick={() => setExplainingModelId(m.id)}
                    title="Grad-CAM Saliency & Heatmap Explainability (F5)"
                  >
                    <Sparkles className="h-2.5 w-2.5 mr-0.5" /> Explain
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-6 text-[10px] text-emerald-400 border-emerald-500/30 hover:bg-emerald-500/10"
                    onClick={() => setEdgeExportModelId(m.id)}
                    title="Edge Accelerator Preset Generator (F9)"
                  >
                    <Cpu className="h-2.5 w-2.5 mr-0.5" /> Edge
                  </Button>
                  <Button size="sm" className="h-6 text-[10px]" onClick={() => doStage(m.id, 'Staging')}>Stage</Button>
                  <Button size="sm" className="h-6 text-[10px] bg-emerald-600 text-white" onClick={() => doStage(m.id, 'Production')}>Promote</Button>
                  <Button size="sm" className="h-6 text-[10px]" onClick={() => doStage(m.id, 'Archived')}>Archive</Button>
                  <Button size="sm" className="h-6 text-[10px]" onClick={() => fetchModelUsage(m.id).then(setUsage)}>Usage</Button>
                </span>
              </div>
            ))}
            {usage && <pre className="text-[10px] font-mono text-slate-400 bg-slate-950 p-2 rounded border border-slate-800 overflow-x-auto">{JSON.stringify(usage, null, 1).slice(0, 1200)}</pre>}
          </div>

          <div className="p-4 bg-slate-900/70 border border-slate-800 rounded-xl space-y-2">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200 flex items-center gap-2"><Rocket className="h-4 w-4" /> Export & Benchmark</h3>
            <div className="flex gap-2">
              <Button size="sm" className="bg-orange-600 text-white text-xs" onClick={() => doBench(models.find((m) => m.stage === 'Production')?.id)} data-testid="btn-benchmark">Benchmark ONNX + OpenVINO</Button>
            </div>
            <div className="overflow-x-auto">
              <table className="text-[11px] w-full">
                <thead><tr className="text-slate-400 text-left"><th className="p-1">format</th><th className="p-1">mAP50</th><th className="p-1">mAP50-95</th><th className="p-1">latency</th><th className="p-1">size</th></tr></thead>
                <tbody>{benches.map((b) => <tr key={b.id} className="border-t border-slate-800"><td className="p-1 font-mono text-slate-100">{b.format}</td><td className="p-1 font-mono">{b.map50}</td><td className="p-1 font-mono">{b.map50_95}</td><td className="p-1 font-mono">{b.latency_ms}ms</td><td className="p-1 font-mono">{b.size_mb}MB</td></tr>)}</tbody>
              </table>
            </div>
          </div>

          <div className="p-4 bg-slate-900/70 border border-slate-800 rounded-xl space-y-2">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200 flex items-center gap-2"><KeyRound className="h-4 w-4" /> Prediction API key</h3>
            <Button size="sm" className="text-xs" onClick={async () => { const k = await createApiKey('studio-key'); setApiKey(k.raw_key || ''); }}>Create key</Button>
            {apiKey && <p className="text-[11px] font-mono text-emerald-300 break-all">X-API-Key: {apiKey} — POST /v1/models/&lt;id&gt;/predict</p>}
          </div>
        </div>
      </div>

      {viewingMatrixRun && (
        <ConfusionMatrixModal
          runId={viewingMatrixRun.id}
          runName={viewingMatrixRun.name}
          isOpen={!!viewingMatrixRun}
          onClose={() => setViewingMatrixRun(null)}
        />
      )}

      {explainingModelId && (
        <ExplainabilityModal
          modelId={explainingModelId}
          onClose={() => setExplainingModelId(null)}
        />
      )}

      {edgeExportModelId && (
        <EdgeExportModal
          modelId={edgeExportModelId}
          onClose={() => setEdgeExportModelId(null)}
        />
      )}
    </div>
  );
};
