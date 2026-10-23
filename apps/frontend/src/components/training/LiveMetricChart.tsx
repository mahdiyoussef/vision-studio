import React from 'react';
import { TrainingMetricPoint } from '@/api/trainingApi';
import { Activity } from 'lucide-react';

interface LiveMetricChartProps {
  metrics: TrainingMetricPoint[];
  status: string;
}

export const LiveMetricChart: React.FC<LiveMetricChartProps> = ({ metrics, status }) => {
  const latest = metrics.length > 0 ? metrics[metrics.length - 1] : { box_loss: 0, cls_loss: 0, map50: 0, map50_95: 0, epoch: 0 };

  return (
    <div data-testid="live-metric-chart-container" className="space-y-4">
      {metrics.length === 0 ? (
        <div className="h-64 border border-dashed border-slate-800 rounded-lg flex flex-col items-center justify-center text-slate-500 space-y-2">
          <Activity className="h-8 w-8 text-slate-600 animate-pulse" />
          <p className="text-xs">
            {status === 'running'
              ? 'Waiting for first epoch metrics...'
              : 'Start a training run to watch live loss and mAP metrics stream in real-time.'}
          </p>
        </div>
      ) : (
        <>

      {/* Metric Summary Cards */}
      <div className="grid grid-cols-4 gap-3 text-xs">
        <div className="p-3 bg-slate-900 border border-slate-800 rounded-lg">
          <p className="text-[11px] text-slate-400">Box Loss</p>
          <p className="text-base font-bold font-mono text-rose-400" data-testid="metric-box-loss">
            {latest.box_loss.toFixed(4)}
          </p>
        </div>
        <div className="p-3 bg-slate-900 border border-slate-800 rounded-lg">
          <p className="text-[11px] text-slate-400">Class Loss</p>
          <p className="text-base font-bold font-mono text-amber-400" data-testid="metric-cls-loss">
            {latest.cls_loss.toFixed(4)}
          </p>
        </div>
        <div className="p-3 bg-slate-900 border border-slate-800 rounded-lg">
          <p className="text-[11px] text-slate-400">mAP @ 0.50</p>
          <p className="text-base font-bold font-mono text-emerald-400" data-testid="metric-map50">
            {(latest.map50 * 100).toFixed(1)}%
          </p>
        </div>
        <div className="p-3 bg-slate-900 border border-slate-800 rounded-lg">
          <p className="text-[11px] text-slate-400">mAP @ 0.50:0.95</p>
          <p className="text-base font-bold font-mono text-blue-400" data-testid="metric-map50-95">
            {(latest.map50_95 * 100).toFixed(1)}%
          </p>
        </div>
      </div>

      {/* Epoch Metrics Timeline Table / Visual Bars */}
      <div className="bg-slate-900 border border-slate-800 rounded-lg p-3 space-y-2">
        <div className="flex justify-between items-center text-xs text-slate-400 border-b border-slate-800 pb-2">
          <span className="font-semibold">Epoch Progress ({metrics.length} Epochs)</span>
          <span className="font-mono text-[11px]">Latest: Epoch {latest.epoch}</span>
        </div>

        <div className="space-y-1.5 max-h-48 overflow-y-auto pr-1">
          {metrics.map((m) => (
            <div
              key={m.epoch}
              data-testid={`metric-row-epoch-${m.epoch}`}
              className="flex items-center justify-between text-[11px] font-mono p-1.5 rounded bg-slate-950/60 border border-slate-800/60 hover:border-slate-700"
            >
              <span className="text-slate-300 font-bold w-16">Epoch {m.epoch}</span>
              <span className="text-rose-400">Box: {m.box_loss.toFixed(4)}</span>
              <span className="text-amber-400">Cls: {m.cls_loss.toFixed(4)}</span>
              <span className="text-emerald-400">mAP50: {(m.map50 * 100).toFixed(1)}%</span>
              <span className="text-blue-400">mAP50-95: {(m.map50_95 * 100).toFixed(1)}%</span>
            </div>
          ))}
        </div>
      </div>
        </>
      )}
    </div>
  );
};

