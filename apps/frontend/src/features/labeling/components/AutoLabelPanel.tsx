import { useState } from 'react';
import { Button } from '@/shared/components/ui/button';

interface Props {
  disabled: boolean;
  canApply: boolean;
  onRequest: (confidence: number, persist: boolean) => void;
}

export function AutoLabelPanel({ disabled, canApply, onRequest }: Props) {
  const [confidence, setConfidence] = useState(0.35);
  return (
    <div className="flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-900/70 p-2">
      <label className="flex items-center gap-2 text-[11px] text-slate-300">
        Confidence
        <input type="range" min={0.1} max={0.9} step={0.05} value={confidence}
          onChange={(e) => setConfidence(Number(e.target.value))} className="w-16" data-testid="autolabel-conf" />
      </label>
      <span className="font-mono text-[11px] text-slate-400">{confidence.toFixed(2)}</span>
      <Button size="sm" onClick={() => onRequest(confidence, false)} disabled={disabled}
        variant="outline" data-testid="btn-autolabel-preview">Preview</Button>
      <Button size="sm" onClick={() => onRequest(confidence, true)} disabled={disabled || !canApply}
        variant="secondary" data-testid="btn-autolabel-apply">Auto-label</Button>
    </div>
  );
}
