import React, { useEffect, useState } from 'react';
import { DatasetVersion, fetchDatasetVersions, createDatasetVersion } from '@/api/studioApi';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Database, History } from 'lucide-react';

export const DatasetVersions: React.FC<{ projectId?: string; onSelect?: (v: DatasetVersion | null) => void }> = ({ projectId, onSelect }) => {
  const [versions, setVersions] = useState<DatasetVersion[]>([]);
  const [desc, setDesc] = useState('');
  const [selectedId, setSelectedId] = useState<string>('');

  const load = async () => {
    if (!projectId) return;
    try { setVersions(await fetchDatasetVersions(projectId)); } catch (e) { console.error(e); }
  };
  useEffect(() => { load(); }, [projectId]);

  const handleSnapshot = async () => {
    if (!projectId) return;
    const v = await createDatasetVersion(projectId, desc || undefined);
    setDesc('');
    await load();
    setSelectedId(v.id);
    onSelect?.(v);
  };

  if (!projectId) return <p className="text-xs text-slate-500">Select a project to manage dataset snapshots.</p>;

  return (
    <div className="p-4 bg-slate-900/70 border border-slate-800 rounded-xl space-y-3">
      <h3 className="text-xs font-bold text-slate-200 uppercase tracking-wider flex items-center gap-2">
        <Database className="h-4 w-4 text-amber-400" /> Dataset Snapshots ({versions.length})
      </h3>
      <div className="flex gap-2">
        <Input value={desc} onChange={(e) => setDesc(e.target.value)} placeholder="e.g. added night images" className="bg-slate-950 border-slate-800 text-xs h-8" data-testid="input-snapshot-desc" />
        <Button size="sm" onClick={handleSnapshot} className="bg-amber-600 hover:bg-amber-500 text-white text-xs" data-testid="btn-snapshot">
          Snapshot
        </Button>
      </div>
      <div className="space-y-1.5 max-h-44 overflow-y-auto">
        <button onClick={() => { setSelectedId(''); onSelect?.(null); }} className={`w-full text-left p-2 rounded-lg border text-xs ${!selectedId ? 'border-blue-500/50 bg-blue-600/10 text-slate-100' : 'border-slate-800 text-slate-400'}`}>
          Live dataset (no pin)
        </button>
        {versions.map((v) => (
          <button key={v.id} onClick={() => { setSelectedId(v.id); onSelect?.(v); }}
            className={`w-full text-left p-2 rounded-lg border ${selectedId === v.id ? 'border-blue-500/50 bg-blue-600/10' : 'border-slate-800 bg-slate-950/40 hover:border-slate-700'}`}>
            <div className="text-xs font-bold text-slate-200 flex items-center gap-2"><History className="h-3 w-3" /> v{v.version} · {v.image_count} imgs · {v.annotation_count} anns</div>
            <div className="text-[11px] text-slate-400 font-mono truncate">{v.sha256.slice(0, 12)}… {v.description || ''}</div>
          </button>
        ))}
      </div>
    </div>
  );
};
