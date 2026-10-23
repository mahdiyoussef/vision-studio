import React, { useEffect, useState } from 'react';
import { HealthResponse, fetchHealth } from '@/api/studioApi';
import { HeartPulse } from 'lucide-react';

export const DatasetHealth: React.FC<{ projectId?: string }> = ({ projectId }) => {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  useEffect(() => {
    if (!projectId) return;
    fetchHealth(projectId).then(setHealth).catch(console.error);
  }, [projectId]);
  if (!projectId) return null;
  if (!health) return <p className="text-xs text-slate-500">Loading health…</p>;
  const sevColor = (s: string) => s === 'critical' ? 'text-rose-400 border-rose-500/40 bg-rose-500/10' : s === 'warning' ? 'text-amber-400 border-amber-500/40 bg-amber-500/10' : 'text-sky-400 border-sky-500/40 bg-sky-500/10';
  return (
    <div className="p-4 bg-slate-900/70 border border-slate-800 rounded-xl space-y-3" data-testid="dataset-health">
      <h3 className="text-xs font-bold text-slate-200 uppercase tracking-wider flex items-center gap-2">
        <HeartPulse className="h-4 w-4 text-emerald-400" /> Dataset Health · {health.image_count} imgs / {health.annotation_count} anns
      </h3>
      <div className="flex flex-wrap gap-2">
        {Object.entries(health.class_distribution).map(([cls, n]) => (
          <span key={cls} className="text-[11px] px-2 py-1 rounded border border-slate-700 bg-slate-950 text-slate-300">{cls}: <b>{n}</b></span>
        ))}
        <span className="text-[11px] px-2 py-1 rounded border border-slate-700 bg-slate-950 text-slate-400">imbalance ×{health.imbalance_ratio}</span>
      </div>
      {health.flags.length === 0 && <p className="text-xs text-emerald-400">No issues detected — dataset looks balanced.</p>}
      <div className="space-y-1.5">
        {health.flags.map((f, i) => (
          <div key={i} className={`text-[11px] px-2.5 py-1.5 rounded border ${sevColor(f.severity)}`}>{f.message}</div>
        ))}
      </div>
    </div>
  );
};
