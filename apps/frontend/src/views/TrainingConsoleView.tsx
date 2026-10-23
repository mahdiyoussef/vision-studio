import React, { useState, useEffect } from 'react';
import {
  TrainingRun,
  TrainingMetricPoint,
  createTrainingRun,
  fetchTrainingRuns,
  cancelTrainingRun,
  subscribeToTrainingMetrics,
} from '@/api/trainingApi';
import { fetchAugmentationRecipes, AugmentationRecipe } from '@/api/augmentationApi';
import { DatasetVersions } from '@/components/datasets/DatasetVersions';
import { DatasetVersion, fetchTrainingPresets } from '@/api/studioApi';
import { YamlConfigEditor } from '@/components/training/YamlConfigEditor';
import { LiveMetricChart } from '@/components/training/LiveMetricChart';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { PlayCircle, StopCircle, Cpu, Clock, CheckCircle2, XCircle, AlertTriangle, RefreshCw } from 'lucide-react';

interface TrainingConsoleViewProps {
  projectId?: string;
}

const DEFAULT_CONFIG_YAML = `epochs: 10
batch: 16
imgsz: 640
optimizer: SGD
lr0: 0.01
workers: 4
`;

export const TrainingConsoleView: React.FC<TrainingConsoleViewProps> = ({ projectId }) => {
  const [runs, setRuns] = useState<TrainingRun[]>([]);
  const [recipes, setRecipes] = useState<AugmentationRecipe[]>([]);
  const [selectedRun, setSelectedRun] = useState<TrainingRun | null>(null);

  // Form state
  const [runName, setRunName] = useState('yolov8n-run-1');
  const [modelVariant, setModelVariant] = useState('yolov8n.pt');
  const [selectedRecipeId, setSelectedRecipeId] = useState<string>('');
  const [selectedVersion, setSelectedVersion] = useState<DatasetVersion | null>(null);
  const [presets, setPresets] = useState<{ name: string; yaml: string }[]>([]);
  const [configYaml, setConfigYaml] = useState(DEFAULT_CONFIG_YAML);
  const [isConfigValid, setIsConfigValid] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Live metrics for currently active/selected run
  const [activeMetrics, setActiveMetrics] = useState<TrainingMetricPoint[]>([]);

  const loadRuns = async () => {
    if (!projectId) return;
    try {
      const data = await fetchTrainingRuns(projectId);
      setRuns(data);
      if (data.length > 0 && !selectedRun) {
        setSelectedRun(data[0]);
        setActiveMetrics(data[0].metrics_history || []);
      }
    } catch (err) {
      console.error('Failed to load training runs:', err);
    }
  };

  const loadRecipes = async () => {
    if (!projectId) return;
    try {
      const data = await fetchAugmentationRecipes(projectId);
      setRecipes(data);
    } catch (err) {
      console.error('Failed to load augmentation recipes:', err);
    }
  };

  useEffect(() => {
    loadRuns();
    loadRecipes();
    fetchTrainingPresets().then(setPresets).catch(() => {});
  }, [projectId]);

  // Subscribe to live WebSocket metrics when a run is active
  useEffect(() => {
    if (!selectedRun?.id) return;

    // Initialize metrics with existing history if available
    setActiveMetrics(selectedRun.metrics_history || []);

    const unsubscribe = subscribeToTrainingMetrics(
      selectedRun.id,
      (metricPoint) => {
        setActiveMetrics((prev) => {
          if (prev.some((m) => m.epoch === metricPoint.epoch)) {
            return prev.map((m) => (m.epoch === metricPoint.epoch ? metricPoint : m));
          }
          return [...prev, metricPoint];
        });
      },
      (newStatus) => {
        setSelectedRun((prev) => (prev ? { ...prev, status: newStatus as any } : null));
      }
    );
    return () => unsubscribe();
  }, [selectedRun?.id]);




  const handleLaunchRun = async () => {
    console.log('[DEBUG] handleLaunchRun clicked! projectId:', projectId, 'isConfigValid:', isConfigValid, 'runName:', runName);
    if (!projectId || !isConfigValid || !runName.trim()) {
      console.warn('[DEBUG] handleLaunchRun returning early! Validation check failed.');
      return;
    }
    setIsSubmitting(true);
    try {
      console.log('[DEBUG] Calling createTrainingRun API...');
      const newRun = await createTrainingRun(projectId, {
        name: runName,
        model_variant: modelVariant,
        augmentation_recipe_id: selectedRecipeId || undefined,
        dataset_version_id: selectedVersion?.id || undefined,
        config_yaml: configYaml,
      });

      console.log('[DEBUG] newRun created:', newRun);
      setRuns((prev) => [newRun, ...prev]);
      setSelectedRun(newRun);
      setActiveMetrics([]);
      setRunName(`yolov8n-run-${runs.length + 2}`);
    } catch (err: any) {
      console.error('[DEBUG] createTrainingRun error:', err);
      alert(err.message || 'Failed to launch training run');
    } finally {
      setIsSubmitting(false);
    }
  };


  const handleCancelRun = async () => {
    if (!selectedRun) return;
    try {
      await cancelTrainingRun(selectedRun.id);
      setSelectedRun({ ...selectedRun, status: 'cancelled' });
      loadRuns();
    } catch (err: any) {
      alert(err.message || 'Failed to cancel training run');
    }
  };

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
          <span className="flex items-center gap-1 text-[11px] font-semibold text-blue-400 bg-blue-500/10 border border-blue-500/30 px-2 py-0.5 rounded animate-pulse" data-testid="status-running">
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
    <div className="p-6 space-y-6 max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex justify-between items-center">
        <div>
          <h2 className="text-xl font-bold text-slate-100 flex items-center gap-2">
            <Cpu className="h-5 w-5 text-blue-400" /> Training Console (YOLO Detection)
          </h2>
          <p className="text-xs text-slate-400 mt-1">
            Configure YAML hyperparameters, launch background Ultralytics jobs, and monitor live epoch metrics.
          </p>
        </div>
      </div>

      {/* Main Grid */}
      <div className="grid grid-cols-12 gap-6">
        {/* Left Column: Launch Configuration */}
        <div className="col-span-5 p-4 bg-slate-900/70 border border-slate-800 rounded-xl space-y-4 flex flex-col justify-between">
          <div className="space-y-4">
            <h3 className="text-xs font-bold text-slate-200 uppercase tracking-wider">Configure Training Run</h3>

            <div className="space-y-3">
              <div>
                <label className="text-xs font-semibold text-slate-300">Run Name</label>
                <Input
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
                    className="w-full bg-slate-950 border border-slate-800 text-slate-200 text-xs h-8 rounded-md px-2 mt-1 focus:outline-none focus:border-blue-500"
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
                    className="w-full bg-slate-950 border border-slate-800 text-slate-200 text-xs h-8 rounded-md px-2 mt-1 focus:outline-none focus:border-blue-500"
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
                      className="text-[10px] px-2 py-1 rounded border border-slate-700 bg-slate-950 text-slate-300 hover:border-blue-500">
                      Preset: {p.name}
                    </button>
                  ))}
                </div>
              )}

              <DatasetVersions projectId={projectId} onSelect={setSelectedVersion} />
            </div>
          </div>

          <Button
            data-testid="btn-launch-training"
            size="sm"
            onClick={handleLaunchRun}
            disabled={isSubmitting || !isConfigValid || !runName.trim()}
            className="w-full bg-blue-600 hover:bg-blue-500 text-white font-medium text-xs shadow-sm shadow-blue-500/20 py-2"
          >
            <PlayCircle className="h-4 w-4 mr-1.5" /> Launch Background Training Job
          </Button>
        </div>

        {/* Right Column: Active Run Dashboard & History */}
        <div className="col-span-7 space-y-6">
          {/* Active / Selected Run Overview Header */}
          <div className="p-4 bg-slate-900/70 border border-slate-800 rounded-xl space-y-4">
            <div className="flex justify-between items-center pb-3 border-b border-slate-800">
              <div>
                <h3 className="text-sm font-bold text-slate-100 flex items-center gap-2">
                  {selectedRun ? selectedRun.name : 'No Active Training Run'}
                  {selectedRun && renderStatusBadge(selectedRun.status)}
                </h3>
                {selectedRun && (
                  <p className="text-[11px] font-mono text-slate-400 mt-0.5">
                    ID: {selectedRun.id} | Model: {selectedRun.model_variant}
                  </p>
                )}
              </div>

              {selectedRun && (selectedRun.status === 'running' || selectedRun.status === 'queued') && (
                <Button
                  data-testid="btn-cancel-training"
                  size="sm"
                  variant="outline"
                  onClick={handleCancelRun}
                  className="border-rose-500/40 text-rose-400 hover:bg-rose-500/10 text-xs h-7 px-2.5"
                >
                  <StopCircle className="h-3.5 w-3.5 mr-1" /> Cancel Job
                </Button>
              )}
            </div>

            {/* Live Chart */}
            <LiveMetricChart
              metrics={activeMetrics}
              status={selectedRun?.status || 'idle'}
            />
          </div>

          {/* Historical Runs Table */}
          <div className="p-4 bg-slate-900/70 border border-slate-800 rounded-xl space-y-3">
            <h3 className="text-xs font-bold text-slate-200 uppercase tracking-wider">Training History ({runs.length})</h3>

            {runs.length === 0 ? (
              <p className="text-xs text-slate-500 py-4 text-center">No previous training runs for this project.</p>
            ) : (
              <div className="space-y-1.5 max-h-48 overflow-y-auto pr-1">
                {runs.map((r) => (
                  <div
                    key={r.id}
                    data-testid={`run-history-row-${r.id}`}
                    onClick={() => {
                      setSelectedRun(r);
                      setActiveMetrics(r.metrics_history || []);
                    }}
                    className={`p-2.5 rounded-lg border flex items-center justify-between cursor-pointer transition-all ${
                      selectedRun?.id === r.id
                        ? 'bg-blue-600/10 border-blue-500/50'
                        : 'bg-slate-900 border-slate-800/80 hover:border-slate-700'
                    }`}
                  >
                    <div>
                      <span className="text-xs font-bold text-slate-200">{r.name}</span>
                      <span className="text-[11px] text-slate-400 font-mono ml-2">({r.model_variant})</span>
                    </div>

                    <div className="flex items-center gap-3">
                      {renderStatusBadge(r.status)}
                      <span className="text-[10px] text-slate-500 font-mono">
                        {new Date(r.created_at).toLocaleTimeString()}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
