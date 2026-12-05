import React, { useEffect, useState } from 'react';
import { DatasetVersion, fetchDatasetVersions, createDatasetVersion } from '@/api/studioApi';
import { DatasetDiffModal } from '@/components/datasets/DatasetDiffModal';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Database, History, GitCompare } from 'lucide-react';

export const DatasetVersions: React.FC<{ projectId?: string; onSelect?: (v: DatasetVersion | null) => void; onOpenImage?: (mediaId: string, annotationId?: string) => void }> = ({ projectId, onSelect, onOpenImage }) => {
  const [versions, setVersions] = useState<DatasetVersion[]>([]);
  const [desc, setDesc] = useState('');
  const [holdoutRatio, setHoldoutRatio] = useState('0.1');
  const [snapshotting, setSnapshotting] = useState(false);
  const [snapshotError, setSnapshotError] = useState('');
  const [selectedId, setSelectedId] = useState<string>('');
  const [diffPair, setDiffPair] = useState<[string, string] | null>(null);

  const load = async () => {
    if (!projectId) return;
    try { setVersions(await fetchDatasetVersions(projectId)); } catch (e) { console.error(e); }
  };
  useEffect(() => { load(); }, [projectId]);

  const handleSnapshot = async () => {
    if (!projectId || snapshotting) return;
    setSnapshotting(true);
    setSnapshotError('');
    try {
      const version = await createDatasetVersion(projectId, desc.trim() || undefined, 0.8, Number(holdoutRatio));
      setDesc('');
      await load();
      setSelectedId(version.id);
      onSelect?.(version);
    } catch (error) {
      setSnapshotError(error instanceof Error ? error.message : 'Could not capture the dataset.');
    } finally {
      setSnapshotting(false);
    }
  };

  if (!projectId) return <p className="text-xs text-slate-500">Select a project to manage dataset snapshots.</p>;

  return (
    <div className="p-4 bg-slate-900/70 border border-slate-800 rounded-xl space-y-3">
      <div className="flex items-center justify-between">
        <h3 className="text-xs font-semibold text-slate-200 flex items-center gap-2">
          <Database className="h-4 w-4 text-amber-400" /> Dataset Snapshots ({versions.length})
        </h3>
        {versions.length >= 2 && (
          <Button
            size="sm"
            variant="ghost"
            onClick={() => setDiffPair([versions[1].id, versions[0].id])}
            className="h-6 text-[11px] text-amber-400 hover:text-amber-300 p-1"
            title="Semantic diff between last 2 versions"
          >
            <GitCompare className="h-3 w-3 mr-1" /> Diff v{versions[1].version} vs v{versions[0].version}
          </Button>
        )}
      </div>
      <div className="flex gap-2">
        <Input aria-label="Snapshot description" value={desc} onChange={(e) => setDesc(e.target.value)} placeholder="e.g. added night images" className="bg-slate-950 border-slate-800 text-xs h-8" data-testid="input-snapshot-desc" />
        <label className="sr-only" htmlFor="snapshot-holdout-ratio">Reserved holdout</label>
        <select id="snapshot-holdout-ratio" aria-label="Reserved holdout" value={holdoutRatio}
          onChange={(event) => setHoldoutRatio(event.target.value)}
          className="bg-slate-950 border border-slate-800 rounded-md px-2 text-xs text-slate-200">
          <option value="0.1">10% holdout</option>
          <option value="0.2">20% holdout</option>
          <option value="0">No holdout (exploration)</option>
        </select>
        <Button size="sm" variant="outline" onClick={handleSnapshot} disabled={snapshotting} data-testid="btn-snapshot">
          {snapshotting ? 'Capturing…' : 'Snapshot'}
        </Button>
      </div>
      {snapshotError && <p role="alert" className="text-xs text-amber-200">{snapshotError}</p>}
      <div className="space-y-1.5 max-h-44 overflow-y-auto">
        <button aria-pressed={!selectedId} onClick={() => { setSelectedId(''); onSelect?.(null); }} className={`w-full text-left p-2 rounded-lg border text-xs ${!selectedId ? 'border-brand-500/50 bg-brand-600/10 text-slate-100' : 'border-slate-800 text-slate-400'}`}>
          Capture project at training launch
        </button>
        {versions.map((v, i) => (
          <div key={v.id} className="flex items-center gap-1">
            <button aria-pressed={selectedId === v.id} onClick={() => { setSelectedId(v.id); onSelect?.(v); }}
              className={`flex-1 text-left p-2 rounded-lg border ${selectedId === v.id ? 'border-brand-500/50 bg-brand-600/10' : 'border-slate-800 bg-slate-950/40 hover:border-slate-700'}`}>
              <div className="text-xs font-semibold text-slate-200 flex items-center gap-2"><History className="h-3 w-3" /> v{v.version} · {v.image_count} imgs · {v.annotation_count} anns</div>
              <div className="text-[11px] text-slate-400">{Math.round(v.train_ratio * 100)}% train · {Math.round((1 - v.train_ratio - v.holdout_ratio) * 100)}% validation · {Math.round(v.holdout_ratio * 100)}% holdout</div>
              <div className="text-[11px] text-slate-400 font-mono truncate">{v.sha256.slice(0, 12)}… {v.description || ''}</div>
            </button>
            {i + 1 < versions.length && (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => setDiffPair([versions[i + 1].id, v.id])}
                className="h-8 w-8 p-0 text-slate-500 hover:text-amber-400"
                title={`Diff with v${versions[i + 1].version}`}
              >
                <GitCompare className="h-3.5 w-3.5" />
              </Button>
            )}
          </div>
        ))}
      </div>

      {diffPair && (
        <DatasetDiffModal
          v1Id={diffPair[0]}
          v2Id={diffPair[1]}
          isOpen={!!diffPair}
          onClose={() => setDiffPair(null)}
          onOpenImage={onOpenImage}
        />
      )}
    </div>
  );
};
