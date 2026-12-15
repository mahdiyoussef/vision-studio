import React, { useState, useEffect } from 'react';
import {
  TrainingRun,
  TrainingStreamState,
  createTrainingRun,
  fetchTrainingRuns,
  cancelTrainingRun,
  subscribeToTrainingMetrics,
  preflightTraining,
  type TrainingPreflight,
} from '@/features/training/api/trainingApi';
import { fetchAugmentationRecipes, AugmentationRecipe } from '@/features/augmentation/api/augmentationApi';
import { DatasetVersions } from '@/features/datasets/components/DatasetVersions';
import { DatasetVersion, fetchTrainingPresets } from '@/services/studioApi';
import { YamlConfigEditor } from '@/features/training/components/YamlConfigEditor';
import { LiveMetricChart } from '@/features/training/components/LiveMetricChart';
import { Button } from '@/shared/components/ui/button';
import { Input } from '@/shared/components/ui/input';
import { WorkspaceHeading } from '@/shared/components/WorkspaceHeading';
import { PlayCircle, StopCircle, Clock, CheckCircle2, XCircle, AlertTriangle, RefreshCw } from 'lucide-react';

interface TrainingConsoleViewProps {
  projectId?: string;
  defaultTrainingDevice?: string;
  onOpenDatasetImage?: (mediaId: string, annotationId?: string) => void;
}

const DEFAULT_CONFIG_YAML = `epochs: 10
batch: 16
imgsz: 640
optimizer: SGD
lr0: 0.01
workers: 4
`;

export const TrainingConsoleView: React.FC<TrainingConsoleViewProps> = ({ projectId, defaultTrainingDevice = 'auto', onOpenDatasetImage }) => {
  const [runs, setRuns] = useState<TrainingRun[]>([]);
  const [recipes, setRecipes] = useState<AugmentationRecipe[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<string>();
  const [connection, setConnection] = useState<TrainingStreamState>('connecting');
  const [loadError, setLoadError] = useState('');
  const [configurationError, setConfigurationError] = useState('');
  const [launchError, setLaunchError] = useState('');
  const [cancelError, setCancelError] = useState('');
  const [cancelPending, setCancelPending] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [streamRetry, setStreamRetry] = useState(0);
  const selectedRun = runs.find((run) => run.id === selectedRunId) ?? runs[0];
  const activeRunId = selectedRun?.id;

  // Form state
  const [runName, setRunName] = useState('yolov8n-run-1');
  const [modelVariant, setModelVariant] = useState('yolov8n.pt');
  const [selectedRecipeId, setSelectedRecipeId] = useState<string>('');
  const [selectedVersion, setSelectedVersion] = useState<DatasetVersion | null>(null);
  const [presets, setPresets] = useState<{ name: string; yaml: string }[]>([]);
  const [configYaml, setConfigYaml] = useState(() => defaultTrainingDevice === 'auto' ? DEFAULT_CONFIG_YAML
    : `${DEFAULT_CONFIG_YAML}device: "${defaultTrainingDevice.replace(/^cuda:/, '')}"\n`);
  const [isConfigValid, setIsConfigValid] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [demoMode, setDemoMode] = useState(false);
  const [preflight, setPreflight] = useState<TrainingPreflight>();

  useEffect(() => {
    setSelectedRunId(undefined);
    setRuns([]);
    setRecipes([]);
    setSelectedRecipeId('');
    setSelectedVersion(null);
    setLoadError('');
    setConfigurationError('');
    setLaunchError('');
    setCancelError('');
  }, [projectId]);

  useEffect(() => {
    if (!projectId) return;

    let active = true;
    setConfigurationError('');
    void Promise.allSettled([fetchAugmentationRecipes(projectId), fetchTrainingPresets()]).then(([recipeResult, presetResult]) => {
      if (!active) return;
      if (recipeResult.status === 'fulfilled') setRecipes(recipeResult.value);
      if (presetResult.status === 'fulfilled') setPresets(presetResult.value);
      if (recipeResult.status === 'rejected' || presetResult.status === 'rejected') {
        setConfigurationError('Some recipes or presets are unavailable. Refresh jobs to try again.');
      }
    });
    return () => { active = false; };
  }, [projectId, refresh]);

  useEffect(() => {
    if (!projectId) return;
    let active = true;
    const load = async () => {
      try {
        const data = await fetchTrainingRuns(projectId);
        if (!active) return;
        setLoadError('');
        setRuns((current) => data.map((run) => {
          if (run.id !== activeRunId || connection !== 'live') return run;
          // The selected job is updated by its ordered event stream.
          return current.find((row) => row.id === run.id) ?? run;
        }));
      } catch (cause) {
        if (active) setLoadError(cause instanceof Error ? cause.message : 'Could not load training jobs. Retrying…');
      }
    };
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      await load();
      if (active) timer = setTimeout(poll, 2000);
    };
    void poll();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [projectId, activeRunId, connection, refresh]);

  useEffect(() => {
    if (!activeRunId) return;
    setCancelError('');
    const updateRun = (update: (run: TrainingRun) => TrainingRun) => {
      setRuns((current) => current.map((run) => run.id === activeRunId ? update(run) : run));
    };
    return subscribeToTrainingMetrics(
      activeRunId,
      (point) => updateRun((run) => ({
        ...run,
        metrics_history: [...run.metrics_history.filter((metric) => metric.epoch !== point.epoch), point]
          .sort((left, right) => left.epoch - right.epoch),
      })),
      (status, details) => updateRun((run) => ({
        ...run,
        status,
        attempt: details?.attempt ?? run.attempt,
        error_message: details?.error ?? undefined,
        checkpoint_path: details?.checkpoint_path ?? undefined,
        metrics_history: details?.metrics_history ?? (details?.reset_metrics ? [] : run.metrics_history),
      })),
      setConnection,
    );
  }, [activeRunId, streamRetry]);

  const handlePreflight = async () => {
    if (!projectId || !isConfigValid || !runName.trim()) return;
    setLaunchError('');
    try {
      setPreflight(await preflightTraining(projectId, {
        name: runName,
        model_variant: modelVariant,
        augmentation_recipe_id: selectedRecipeId || undefined,
        dataset_version_id: selectedVersion?.id || undefined,
        config_yaml: configYaml,
        demo_mode: demoMode,
      }));
    } catch (cause) {
      setLaunchError(cause instanceof Error ? cause.message : 'Could not run training preflight.');
    }
  };

  const handleLaunchRun = async () => {
    if (!projectId || !isConfigValid || !runName.trim() || isSubmitting) {
      return;
    }
    setIsSubmitting(true);
    setLaunchError('');
    try {
      const newRun = await createTrainingRun(projectId, {
        name: runName,
        model_variant: modelVariant,
        augmentation_recipe_id: selectedRecipeId || undefined,
        dataset_version_id: selectedVersion?.id || undefined,
        config_yaml: configYaml,
        demo_mode: demoMode,
      });

      setRuns((prev) => [newRun, ...prev]);
      setSelectedRunId(newRun.id);
      setRunName(`yolov8n-run-${runs.length + 2}`);
    } catch (cause) {
      setLaunchError(cause instanceof Error ? cause.message : 'Could not launch the training run.');
    } finally {
      setIsSubmitting(false);
    }
  };


  const handleCancelRun = async () => {
    if (!selectedRun || cancelPending) return;
    setCancelPending(true);
    setCancelError('');
    const id = selectedRun.id;
    try {
      const result = await cancelTrainingRun(id);
      setRuns((current) => current.map((run) => run.id === id ? { ...run, status: result.status } : run));
      setRefresh((value) => value + 1);
    } catch (cause) {
      setCancelError(cause instanceof Error ? cause.message : 'Could not cancel the job. Try again.');
    } finally {
      setCancelPending(false);
    }
  };

  const activeJob = selectedRun?.status === 'queued' || selectedRun?.status === 'running';

  const renderStatusBadge = (status: string) => {
    switch (status) {
      case 'queued':
        return (
          <span className="flex items-center gap-1 text-[11px] font-semibold text-amber-400 bg-amber-500/10 border border-amber-500/30 px-2 py-0.5 rounded">
            <Clock className="h-3 w-3" /> Queued
          </span>
        );
      case 'running':
        return (
          <span className="flex items-center gap-1 text-[11px] font-semibold text-brand-400 bg-brand-500/10 border border-brand-500/30 px-2 py-0.5 rounded" data-testid="status-running">
            <RefreshCw className="h-3 w-3 animate-spin" /> Running
          </span>
        );
      case 'completed':
        return (
          <span className="flex items-center gap-1 text-[11px] font-semibold text-emerald-400 bg-emerald-500/10 border border-emerald-500/30 px-2 py-0.5 rounded" data-testid="status-completed">
            <CheckCircle2 className="h-3 w-3" /> Completed
          </span>
        );
      case 'failed':
        return (
          <span className="flex items-center gap-1 text-[11px] font-semibold text-rose-400 bg-rose-500/10 border border-rose-500/30 px-2 py-0.5 rounded">
            <XCircle className="h-3 w-3" /> Failed
          </span>
        );
      case 'cancelled':
        return (
          <span className="flex items-center gap-1 text-[11px] font-semibold text-slate-400 bg-slate-800 border border-slate-700 px-2 py-0.5 rounded" data-testid="status-cancelled">
            <AlertTriangle className="h-3 w-3" /> Cancelled
          </span>
        );
      default:
        return null;
    }
  };

  return (
    <div className="workspace-page">
      <WorkspaceHeading title="Training" description="Configure a YOLO detection run and follow its loss and validation metrics by epoch." />

      <div className="training-grid">
        <section className="panel space-y-4">
          <div className="space-y-4">
            <h2 className="panel-title">Run configuration</h2>
            {configurationError && <p role="status" className="text-xs text-amber-300">{configurationError}</p>}
            {launchError && <p role="alert" className="text-xs text-rose-300">{launchError}</p>}

            <div className="space-y-3">
              <div>
                <label className="text-xs font-semibold text-slate-300" htmlFor="training-run-name">Run Name</label>
                <Input
                  id="training-run-name"
                  maxLength={100}
                  data-testid="input-run-name"
                  value={runName}
                  onChange={(e) => setRunName(e.target.value)}
                  placeholder="e.g. yolov8n-baseline"
                  className="bg-slate-950 border-slate-800 text-slate-200 text-xs h-8 mt-1"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-semibold text-slate-300">Model Variant</label>
                  <select
                    data-testid="select-model-variant"
                    value={modelVariant}
                    onChange={(e) => setModelVariant(e.target.value)}
                    className="w-full bg-slate-950 border border-slate-800 text-slate-200 text-xs h-8 rounded-md px-2 mt-1 focus:outline-none focus:border-brand-500"
                  >
                    <option value="yolov8n.pt">YOLOv8 Nano (yolov8n.pt)</option>
                    <option value="yolov8s.pt">YOLOv8 Small (yolov8s.pt)</option>
                    <option value="yolov11n.pt">YOLOv11 Nano (yolov11n.pt)</option>
                  </select>
                </div>

                <div>
                  <label className="text-xs font-semibold text-slate-300">Augmentation Recipe</label>
                  <select
                    data-testid="select-recipe-id"
                    value={selectedRecipeId}
                    onChange={(e) => setSelectedRecipeId(e.target.value)}
                    className="w-full bg-slate-950 border border-slate-800 text-slate-200 text-xs h-8 rounded-md px-2 mt-1 focus:outline-none focus:border-brand-500"
                  >
                    <option value="">None (Standard Pipeline)</option>
                    {recipes.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.name} (v{r.version})
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <YamlConfigEditor
                value={configYaml}
                onChange={setConfigYaml}
                onValidityChange={setIsConfigValid}
              />

              {presets.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {presets.map((p) => (
                    <button key={p.name} onClick={() => setConfigYaml(p.yaml)}
                      className="text-[11px] px-2 py-1 rounded border border-slate-700 bg-slate-950 text-slate-300 hover:border-brand-500">
                      Preset: {p.name}
                    </button>
                  ))}
                </div>
              )}

              <DatasetVersions projectId={projectId} onSelect={setSelectedVersion} onOpenImage={onOpenDatasetImage} />
            </div>
          </div>

          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={demoMode} onChange={(event) => setDemoMode(event.target.checked)} />
            Demo training for practicing job controls
          </label>
          <Button size="sm" variant="outline" onClick={() => void handlePreflight()}
            disabled={!isConfigValid || !runName.trim()}>
            Check training preflight
          </Button>
          {preflight && (
            <div role="status" className="rounded border border-slate-700 p-2 text-xs">
              <p className={preflight.ready ? 'text-emerald-300' : 'text-amber-300'}>
                {preflight.ready ? 'Preflight ready' : 'Preflight found blockers'}
              </p>
              <p>{preflight.image_count} images · estimated memory {preflight.estimated_memory_mb} MB</p>
              {preflight.issues.map((issue) => <p key={issue.code} className="text-rose-300">{issue.message}</p>)}
            </div>
          )}
          <Button
            data-testid="btn-launch-training"
            size="sm"
            onClick={handleLaunchRun}
            disabled={isSubmitting || !isConfigValid || !runName.trim()}
            className="w-full bg-brand-600 hover:bg-brand-500 text-primary-foreground font-medium text-xs py-2"
          >
            <PlayCircle className="h-4 w-4 mr-1.5" /> {demoMode ? "Launch demo training" : "Launch background training job"}
          </Button>
        </section>

        <div className="min-w-0 space-y-5">
          <section className="panel space-y-4">
            <div className="flex flex-wrap justify-between items-center gap-3 pb-3 border-b border-slate-800">
              <div>
                <h2 className="panel-title flex flex-wrap items-center gap-2">
                  {selectedRun ? selectedRun.name : 'Training metrics'}
                  {selectedRun && renderStatusBadge(selectedRun.status)}
                  {selectedRun && executionLabel(selectedRun.execution_mode)}
                </h2>
                {selectedRun && (
                  <p className="text-[11px] font-mono text-slate-400 mt-0.5">
                    ID: {selectedRun.id} | Model: {selectedRun.model_variant}
                  </p>
                )}
              </div>

              {selectedRun && activeJob && (
                <Button
                  data-testid="btn-cancel-training"
                  size="sm"
                  variant="outline"
                  onClick={handleCancelRun}
                  disabled={cancelPending}
                  className="border-rose-500/40 text-rose-400 hover:bg-rose-500/10 text-xs h-7 px-2.5"
                >
                  <StopCircle className="h-3.5 w-3.5 mr-1" /> {cancelPending ? 'Cancelling…' : 'Cancel Job'}
                </Button>
              )}
            </div>

            {activeJob && (
              <p role="status" className="text-xs text-slate-300">
                {connection === 'reconnecting' ? 'Reconnecting to training progress…'
                  : connection === 'unavailable' ? 'Training progress stream is unavailable.'
                  : connection === 'connecting' ? 'Connecting to training progress…'
                  : 'Live training progress'}
                {!!selectedRun?.attempt && ` · Attempt ${selectedRun.attempt}`}
              </p>
            )}
            {activeJob && connection === 'unavailable' && (
              <Button size="sm" variant="outline" onClick={() => setStreamRetry((previous) => previous + 1)}>Reconnect progress stream</Button>
            )}
            {!!selectedRun?.attempt && selectedRun.attempt > 1 && (
              <p className="text-xs text-slate-400">This attempt started from epoch one using the saved inputs.</p>
            )}
            {cancelError && <p role="alert" className="text-sm text-rose-300">{cancelError}</p>}
            {selectedRun?.error_message && <p role="alert" className="text-sm text-rose-300">{selectedRun.error_message}</p>}

            {/* Live Chart */}
            {selectedRun && selectedRun.execution_mode !== 'real' ? (
              <p className="text-sm text-slate-400">This run has no measured model metrics.</p>
            ) : (
              <LiveMetricChart metrics={selectedRun?.metrics_history ?? []} status={selectedRun?.status || 'idle'} />
            )}
          </section>

          <section className="panel space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h2 className="panel-title">Training jobs <span className="text-xs text-slate-400">({runs.length})</span></h2>
              <Button size="sm" variant="ghost" onClick={() => setRefresh((value) => value + 1)}>Refresh jobs</Button>
            </div>
            {loadError && <p role="status" className="text-xs text-amber-300">{loadError}</p>}

            {runs.length === 0 ? (
              <p className="text-xs text-slate-500 py-4 text-center">No previous training runs for this project.</p>
            ) : (
              <div className="space-y-1.5 max-h-48 overflow-y-auto pr-1">
                {runs.map((r) => (
                  <button
                    type="button"
                    key={r.id}
                    data-testid={`run-history-row-${r.id}`}
                    aria-pressed={selectedRun?.id === r.id}
                    onClick={() => setSelectedRunId(r.id)}
                    className={`flex w-full flex-wrap items-center justify-between gap-2 rounded-lg border p-2.5 text-left transition-colors focus-visible:ring-2 focus-visible:ring-brand-400 ${
                      selectedRun?.id === r.id ? 'border-brand-500/50 bg-brand-600/10'
                        : 'border-slate-800/80 bg-slate-900 hover:border-slate-700'
                    }`}
                  >
                    <span>
                      <span className="text-xs font-semibold text-slate-200">{r.name}</span>
                      <span className="ml-2 font-mono text-[11px] text-slate-400">({r.model_variant})</span>
                    </span>
                    <span className="flex items-center gap-3">
                      {renderStatusBadge(r.status)}
                      {executionLabel(r.execution_mode)}
                      <span className="font-mono text-[11px] text-slate-400">{new Date(r.created_at).toLocaleTimeString()}</span>
                    </span>
                  </button>
                ))}
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
};

function executionLabel(mode: TrainingRun['execution_mode']) {
  return <span className="text-xs text-amber-300">{mode === 'demo' ? 'Demo · Simulated' : mode === 'real' ? 'Real run' : 'Unverified run'}</span>;
}
