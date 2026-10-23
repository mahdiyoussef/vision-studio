import React, { useState } from 'react';
import { autoLabelPreview, autoLabelApply } from '@/api/studioApi';
import { Button } from '@/components/ui/button';
import { Wand2 } from 'lucide-react';

export const AutoLabelPanel: React.FC<{
  mediaId?: string; classId?: string;
  onPreview?: (anns: any[]) => void;
}> = ({ mediaId, classId, onPreview }) => {
  const [conf, setConf] = useState(0.35);
  const [busy, setBusy] = useState(false);
  if (!mediaId) return null;
  const preview = async () => {
    setBusy(true);
    try {
      const anns = await autoLabelPreview(mediaId, conf, classId);
      onPreview?.(anns.map((a: any) => ({
        id: a.id, project_class_id: a.project_class_id,
        annotation_type: a.annotation_type, coordinates: a.coordinates, bbox: a.bbox, area: a.area,
      })));
    } catch (e: any) { alert(e.message); } finally { setBusy(false); }
  };
  const apply = async () => {
    setBusy(true);
    try {
      const anns = await autoLabelApply(mediaId, conf, classId);
      onPreview?.(anns.map((a: any) => ({
        id: a.id, project_class_id: a.project_class_id,
        annotation_type: a.annotation_type, coordinates: a.coordinates, bbox: a.bbox, area: a.area,
      })));
    } catch (e: any) { alert(e.message); } finally { setBusy(false); }
  };
  return (
    <div className="flex items-center gap-2 p-2 bg-slate-900/70 border border-violet-500/30 rounded-lg">
      <Wand2 className="h-4 w-4 text-violet-400" />
      <label className="text-[11px] text-slate-300">conf</label>
      <input type="range" min={0.1} max={0.9} step={0.05} value={conf} onChange={(e) => setConf(parseFloat(e.target.value))} className="w-20" data-testid="autolabel-conf" />
      <span className="text-[11px] font-mono text-slate-400">{conf.toFixed(2)}</span>
      <Button size="sm" onClick={preview} disabled={busy} className="text-[11px] h-7 bg-violet-600/20 border border-violet-500/40 text-violet-300" data-testid="btn-autolabel-preview">Preview</Button>
      <Button size="sm" onClick={apply} disabled={busy} className="text-[11px] h-7 bg-violet-600 text-white" data-testid="btn-autolabel-apply">Auto-label</Button>
    </div>
  );
};
