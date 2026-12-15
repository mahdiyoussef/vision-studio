import React, { useEffect, useState } from 'react';
import { compareRuns, fetchBenchmarks, fetchModels, fetchReleasePolicy, registerModel, runBenchmark, runExports, saveReleasePolicy, updateModelStage, fetchModelUsage, createApiKey, type BenchmarkResult, type ModelVersion, type ReleasePolicy, reRunFromSnapshot } from '@/services/studioApi';
import { fetchTrainingRuns, type TrainingRun } from '@/features/training/api/trainingApi';
import { Button } from '@/shared/components/ui/button';
import { WorkspaceHeading } from '@/shared/components/WorkspaceHeading';
import { DatasetVersions } from '@/features/datasets/components/DatasetVersions';
import { DatasetHealth } from '@/features/datasets/components/DatasetHealth';
import { ConfusionMatrixModal } from '@/features/training/components/ConfusionMatrixModal';
import { ExplainabilityModal } from '@/features/training/components/ExplainabilityModal';
import { EdgeExportModal } from '@/features/training/components/EdgeExportModal';
import { ModelCardDialog } from '@/features/training/components/ModelCardDialog';
import { GitCompare, Package, ArrowUpRight, KeyRound, Table, RotateCcw, ScanLine, Cpu } from 'lucide-react';

const EMPTY_RELEASE_POLICY: ReleasePolicy = {
  min_map50: null, min_map50_95: null, max_latency_ms: null, max_size_mb: null,
};

export const MLOpsView: React.FC<{ projectId?: string; onOpenImage?: (mediaId: string, annotationId?: string) => void }> = ({ projectId, onOpenImage }) => {
  const [runs, setRuns] = useState<TrainingRun[]>([]);
  const [sel, setSel] = useState<string[]>([]);
  const [cmp, setCmp] = useState<any>(null);
  const [models, setModels] = useState<ModelVersion[]>([]);
  const [benches, setBenches] = useState<BenchmarkResult[]>([]);
  const [releasePolicy, setReleasePolicy] = useState<ReleasePolicy>(EMPTY_RELEASE_POLICY);
  const [savingPolicy, setSavingPolicy] = useState(false);
  const [benchmarkRunId, setBenchmarkRunId] = useState('');
  const [measuringSplit, setMeasuringSplit] = useState<'val' | 'holdout' | null>(null);
  const [usage, setUsage] = useState<any>(null);
  const [apiKey, setApiKey] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [exporting, setExporting] = useState(false);
  const [exportPath, setExportPath] = useState('');
  const [viewingMatrixRun, setViewingMatrixRun] = useState<TrainingRun | null>(null);
  const [cardModelId, setCardModelId] = useState<string | null>(null);
  const [explainingModelId, setExplainingModelId] = useState<string | null>(null);
  const [edgeExportModelId, setEdgeExportModelId] = useState<string | null>(null);
  const measuring = measuringSplit !== null;

  const load = async () => {
    if (!projectId) return;
    try {
      const [nextRuns, nextModels, nextBenches, nextPolicy] = await Promise.all([
        fetchTrainingRuns(projectId), fetchModels(projectId), fetchBenchmarks(projectId), fetchReleasePolicy(projectId),
      ]);
      setRuns(nextRuns);
      setModels(nextModels);
      setBenches(nextBenches);
      setReleasePolicy(nextPolicy);
    } catch (reason) { reportError(reason); }
  };
  useEffect(() => { load(); }, [projectId]);

  const toggle = (id: string) => setSel((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id].slice(-4)));
  async function doCompare() {
    if (sel.length < 2) return;
    setError('');
    try {
      setCmp(await compareRuns(sel));
    } catch (reason) {
      reportError(reason);
    }
  }
  function reportError(reason: unknown) {
    setError(reason instanceof Error ? reason.message : 'Could not finish the operation.');
  }
  async function changeRegistry(action: () => Promise<unknown>) {
    setError('');
    try {
      await action();
      await load();
    } catch (reason) {
      reportError(reason);
    }
  }
  async function exportOnnx() {
    if (!projectId || exporting) return;
    setExporting(true);
    setError('');
    setExportPath('');
    try {
      const [result] = await runExports(projectId, ['onnx'], models.find((model) => model.stage === 'Production')?.id);
      setExportPath(result.path);
    } catch (reason) {
      reportError(reason);
    } finally {
      setExporting(false);
    }
  }
  async function measureOnnx(split: 'val' | 'holdout') {
    if (!projectId || !benchmarkRunId || measuring) return;
    setMeasuringSplit(split);
    setError('');
    try {
      const results = split === 'val'
        ? await runBenchmark(projectId, benchmarkRunId)
        : await runBenchmark(projectId, benchmarkRunId, split);
      setBenches((previous) => [...results, ...previous]);
    } catch (reason) {
      reportError(reason);
    } finally {
      setMeasuringSplit(null);
    }
  }
  async function submitReleasePolicy(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!projectId || savingPolicy) return;
    setSavingPolicy(true);
    setError('');
    setNotice('');
    try {
      setReleasePolicy(await saveReleasePolicy(projectId, releasePolicy));
      setNotice('Release quality policy saved.');
    } catch (reason) {
      reportError(reason);
    } finally {
      setSavingPolicy(false);
    }
  }
  function setPolicyValue(key: keyof ReleasePolicy, value: string) {
    setReleasePolicy((current) => ({ ...current, [key]: value === '' ? null : Number(value) }));
  }
  const doReplay = async (runId: string) => {
    if (!confirm('Re-run identical experiment from snapshot?')) return;
    setError('');
    setNotice('');
    try {
      await reRunFromSnapshot(runId);
      setNotice('Experiment replay queued.');
      await load();
    } catch (reason) {
      reportError(reason);
    }
  };

  if (!projectId) return <div className="p-6 text-xs text-slate-500">Select a project to explore experiments.</div>;
  const measured = benches.filter((item) => item.measurement_status === 'measured');
  const historicalCount = benches.length - measured.length;

  return (
    <div className="workspace-page">
      <WorkspaceHeading title="Runs & models" description="Compare training runs, manage registered models, and measure exports." />
      {error && <p role="alert" className="text-sm text-rose-300">{error}</p>}
      {notice && <p role="status" className="text-sm text-emerald-300">{notice}</p>}
      <div className="registry-grid">
        <div className="min-w-0 space-y-4">
          <DatasetVersions projectId={projectId} onOpenImage={onOpenImage} />
          <DatasetHealth projectId={projectId} />
        </div>
        <div className="min-w-0 space-y-4">
          <div className="panel space-y-3">
            <h2 className="panel-title flex items-center gap-2"><GitCompare size={16} aria-hidden="true" /> Experiments ({runs.length})</h2>
            {!runs.length && <p className="text-sm text-slate-400">No training experiments saved for this project.</p>}
            <div className="space-y-1 max-h-36 overflow-y-auto">
              {runs.map((r) => (
                <div key={r.id} className="flex flex-wrap items-center gap-2 text-xs p-1.5 rounded border border-slate-800 bg-slate-950/40">
                  <label className="flex items-center gap-2 text-slate-200 font-semibold">
                    <input type="checkbox" checked={sel.includes(r.id)} onChange={() => toggle(r.id)} />
                    {r.name}
                  </label>
                  <span className="font-mono text-slate-500">{r.model_variant}</span>
                  <span className="text-slate-400">{r.status}</span>
                  <span className="ml-auto text-slate-300">{r.execution_mode === 'demo' ? 'Simulated' : r.execution_mode === 'real' ? 'Real run' : 'Unverified'}</span>
                  {r.execution_mode === 'real' && r.metrics_history.length > 0 && (
                    <dl className="flex flex-wrap gap-3 font-mono text-slate-300">
                      {([
                        ['mAP50', r.metrics_history.at(-1)?.map50],
                        ['Precision', r.metrics_history.at(-1)?.precision],
                        ['Recall', r.metrics_history.at(-1)?.recall],
                      ] as const).filter(([, value]) => typeof value === 'number' && Number.isFinite(value)).map(([label, value]) => (
                        <div key={label}><dt className="inline">{label} </dt><dd className="inline">{value?.toFixed(3)}</dd></div>
                      ))}
                    </dl>
                  )}
                  <div className="flex items-center gap-1">
                    <Button
                      size="sm"
                      variant="outline"
                      className="h-6 text-[11px] text-brand-400 border-brand-500/30 hover:bg-brand-500/10"
                      onClick={(e) => { e.preventDefault(); setViewingMatrixRun(r); }}
                      title="View Confusion Matrix and PR Curve (F6)"
                    >
                      <Table className="h-2.5 w-2.5 mr-0.5" /> Matrix
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      className="h-6 text-[11px] text-emerald-400 border-emerald-500/30 hover:bg-emerald-500/10"
                      onClick={(e) => { e.preventDefault(); doReplay(r.id); }}
                      title="Re-run identical experiment from snapshot (F10)"
                    >
                      <RotateCcw className="h-2.5 w-2.5 mr-0.5" /> Replay
                    </Button>
                    <Button size="sm" variant="outline" disabled={r.status !== "completed" || r.execution_mode !== "real"} className="h-6 text-[11px]" onClick={(event) => { event.preventDefault(); void changeRegistry(() => registerModel(projectId, r.id)); }}>Register</Button>
                  </div>
                </div>
              ))}
            </div>
            <Button size="sm" variant="outline" onClick={doCompare} disabled={sel.length < 2} data-testid="btn-compare">Compare {sel.length} runs</Button>
            {cmp && (
              <div className="overflow-x-auto">
                <table className="text-[11px] w-full border-collapse">
                  <thead><tr><th className="text-left p-1 text-slate-400">param</th>{cmp.runs.map((r: any) => <th key={r.id} className="p-1 text-slate-200">{r.name} · {r.execution_mode === 'demo' ? 'Simulated' : r.execution_mode === 'real' ? 'Real run' : 'Unverified'}</th>)}</tr></thead>
                  <tbody>
                    {cmp.param_keys.map((k: string) => {
                      const vals = cmp.runs.map((r: any) => JSON.stringify(r.params?.[k] ?? '—'));
                      const diff = new Set(vals).size > 1;
                      return <tr key={k} className={diff ? 'bg-brand-600/10' : ''}><td className="p-1 font-mono text-slate-400">{k}</td>{vals.map((v: string, i: number) => <td key={i} className="p-1 font-mono text-slate-200">{v}</td>)}</tr>;
                    })}
                    {cmp.metric_keys.map((k: string) => (
                      <tr key={k}><td className="p-1 font-mono text-emerald-400/80">{k}</td>{cmp.runs.map((r: any) => <td key={r.id} className="p-1 font-mono text-slate-100">{r.execution_mode === 'real' && Number.isFinite(r.final_metrics?.[k]) ? r.final_metrics[k] : '—'}</td>)}</tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <div className="panel space-y-3">
            <h2 className="panel-title">Release quality policy</h2>
            <p className="text-xs text-slate-400">
              Blank limits are not enforced. Saved limits are checked against the exact evaluated artifact before promotion.
            </p>
            <form aria-label="Release quality policy" className="grid gap-3 sm:grid-cols-2" onSubmit={(event) => void submitReleasePolicy(event)}>
              <label className="grid gap-1 text-xs text-slate-300">
                Minimum mAP50
                <input aria-label="Minimum mAP50" className="rounded border border-slate-700 bg-slate-950 p-2 text-slate-100" type="number" min="0" max="1" step="0.01" value={releasePolicy.min_map50 ?? ''} onChange={(event) => setPolicyValue('min_map50', event.target.value)} />
              </label>
              <label className="grid gap-1 text-xs text-slate-300">
                Minimum mAP50–95
                <input aria-label="Minimum mAP50–95" className="rounded border border-slate-700 bg-slate-950 p-2 text-slate-100" type="number" min="0" max="1" step="0.01" value={releasePolicy.min_map50_95 ?? ''} onChange={(event) => setPolicyValue('min_map50_95', event.target.value)} />
              </label>
              <label className="grid gap-1 text-xs text-slate-300">
                Maximum latency (ms/image)
                <input aria-label="Maximum latency (ms/image)" className="rounded border border-slate-700 bg-slate-950 p-2 text-slate-100" type="number" min="0.001" step="0.1" value={releasePolicy.max_latency_ms ?? ''} onChange={(event) => setPolicyValue('max_latency_ms', event.target.value)} />
              </label>
              <label className="grid gap-1 text-xs text-slate-300">
                Maximum model size (MB)
                <input aria-label="Maximum model size (MB)" className="rounded border border-slate-700 bg-slate-950 p-2 text-slate-100" type="number" min="0.001" step="0.1" value={releasePolicy.max_size_mb ?? ''} onChange={(event) => setPolicyValue('max_size_mb', event.target.value)} />
              </label>
              <Button size="sm" type="submit" disabled={savingPolicy} className="w-fit sm:col-span-2">
                {savingPolicy ? 'Saving policy…' : 'Save release policy'}
              </Button>
            </form>
          </div>

          <div className="panel space-y-3">
            <h2 className="panel-title flex items-center gap-2"><Package size={16} aria-hidden="true" /> Model registry ({models.length})</h2>
            {models.map((m) => (
              <div key={m.id} className="flex flex-wrap items-center gap-2 text-xs p-2 rounded border border-slate-800 bg-slate-950/40">
                <span className="font-semibold text-slate-100">v{m.version}</span>
                <span className={`px-1.5 py-0.5 rounded border text-[11px] ${m.stage === 'Production' ? 'text-emerald-400 border-emerald-500/40' : m.stage === 'Staging' ? 'text-amber-400 border-amber-500/40' : 'text-slate-400 border-slate-700'}`}>{m.stage || 'unregistered'}</span>
                <span className="font-mono text-slate-500">{m.training_run_id.slice(0, 8)}</span>
                <span className="ml-auto flex flex-wrap gap-1">
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-6 text-[11px] text-brand-400 border-brand-500/30 hover:bg-brand-500/10"
                    onClick={() => setExplainingModelId(m.id)}
                    title="Grad-CAM Saliency & Heatmap Explainability (F5)"
                  >
                    <ScanLine size={14} aria-hidden="true" /> Explain
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    className="h-6 text-[11px] text-emerald-400 border-emerald-500/30 hover:bg-emerald-500/10"
                    onClick={() => setEdgeExportModelId(m.id)}
                    title="Edge Accelerator Preset Generator (F9)"
                  >
                    <Cpu className="h-2.5 w-2.5 mr-0.5" /> Edge
                  </Button>
                  <Button size="sm" variant="outline" className="h-6 text-[11px]" onClick={() => setCardModelId(m.id)}>Model card</Button>
                  <Button size="sm" variant="outline" disabled={m.stage === 'Staging'} className="h-6 text-[11px]" onClick={() => void changeRegistry(() => updateModelStage(m.id, 'Staging'))}>Stage</Button>
                  <Button size="sm" variant="outline" disabled={m.stage !== 'Staging' || !measured.some((item) => item.training_run_id === m.training_run_id)} className="h-6 text-[11px]" onClick={() => void changeRegistry(() => updateModelStage(m.id, 'Production'))}>Promote</Button>
                  <Button size="sm" variant="outline" disabled={m.stage !== 'Production' && m.stage !== 'Staging'} className="h-6 text-[11px]" onClick={() => void changeRegistry(() => updateModelStage(m.id, 'Archived'))}>Archive</Button>
                  <Button size="sm" variant="outline" className="h-6 text-[11px]" onClick={() => {
                    setError('');
                    setUsage(null);
                    void fetchModelUsage(m.id).then(setUsage).catch(reportError);
                  }}>Usage</Button>
                </span>
              </div>
            ))}
            {usage && <pre className="text-[11px] font-mono text-slate-400 bg-slate-950 p-2 rounded border border-slate-800 overflow-x-auto">{JSON.stringify(usage, null, 1).slice(0, 1200)}</pre>}
          </div>

          <div className="panel space-y-3">
            <h2 className="panel-title flex items-center gap-2"><ArrowUpRight size={16} aria-hidden="true" /> Export & benchmark</h2>
            <Button size="sm" disabled={exporting} onClick={exportOnnx}>Export validated ONNX</Button>
            {exportPath && <p role="status" className="text-xs text-slate-300">ONNX export saved to {exportPath}</p>}
            <div className="flex flex-wrap items-end gap-2 border-t border-slate-800 pt-3">
              <label className="grid gap-1 text-xs text-slate-300">
                Training run to benchmark
                <select className="rounded border border-slate-700 bg-slate-950 p-2 text-slate-100" value={benchmarkRunId} onChange={(event) => setBenchmarkRunId(event.target.value)} disabled={measuring}>
                  <option value="">Choose a completed real run</option>
                  {runs.filter((run) => run.status === 'completed' && run.execution_mode === 'real').map((run) => (
                    <option key={run.id} value={run.id}>{run.name}</option>
                  ))}
                </select>
              </label>
              <Button size="sm" variant="outline" disabled={!benchmarkRunId || measuring}
                onClick={() => void measureOnnx('val')}>Measure ONNX on CPU</Button>
              <Button size="sm" variant="outline" disabled={!benchmarkRunId || measuring}
                onClick={() => void measureOnnx('holdout')}>Evaluate reserved holdout</Button>
            </div>
            <p className="text-xs text-slate-400">Validation supports iteration. When a snapshot reserves a holdout, promotion requires a measured evaluation on it.</p>
            {measuring && <p role="status" className="text-xs text-brand-300">
              {measuringSplit === 'holdout' ? 'Evaluating the exported model on the reserved holdout.' : 'Measuring the exported model on the frozen validation split.'}
            </p>}
            {measured.length > 0 && (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs tabular-nums text-slate-300">
                  <caption className="sr-only">Measured CPU benchmarks</caption>
                  <thead className="text-slate-400"><tr>
                    <th scope="col" className="py-2 pr-3">Run</th>
                    <th scope="col" className="pr-3">mAP50</th>
                    <th scope="col" className="pr-3">mAP50–95</th>
                    <th scope="col" className="pr-3">Mean ms/image</th>
                    <th scope="col" className="pr-3">MiB</th>
                    <th scope="col">Evaluation</th>
                  </tr></thead>
                  <tbody>{measured.map((item) => (
                    <tr key={item.id} className="border-t border-slate-800">
                      <th scope="row" className="py-2 pr-3 font-medium text-slate-100">{runs.find((run) => run.id === item.training_run_id)?.name ?? item.training_run_id}</th>
                      <td className="pr-3">{item.map50.toFixed(3)}</td>
                      <td className="pr-3">{item.map50_95.toFixed(3)}</td>
                      <td className="pr-3">{item.latency_ms.toFixed(1)}</td>
                      <td className="pr-3">{item.size_mb.toFixed(2)}</td>
                      <td>{item.evaluation_split === 'holdout' ? 'Holdout' : 'Validation'} · {item.evaluation_images ?? item.validation_images} images
                        <span className="block text-slate-400">{item.runtime}</span></td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
            )}
            {historicalCount > 0 && (
              <p className="text-xs text-amber-300">Unverified historical records ({historicalCount})</p>
            )}
          </div>

          <div className="panel space-y-3">
            <h2 className="panel-title flex items-center gap-2"><KeyRound size={16} aria-hidden="true" /> Prediction API key</h2>
            <Button size="sm" variant="outline" onClick={() => {
              setError('');
              void createApiKey('studio-key').then((key) => setApiKey(key.raw_key || '')).catch(reportError);
            }}>Create key</Button>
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
          onOpenImage={onOpenImage}
        />
      )}

      {cardModelId && (
        <ModelCardDialog modelId={cardModelId} onClose={() => setCardModelId(null)} onRollback={load} />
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
