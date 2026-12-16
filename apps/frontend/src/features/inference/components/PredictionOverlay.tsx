import { useState } from 'react';
import type { Detection } from '@/services/studioApi';

interface Props {
  source: string;
  filename: string;
  detections: Detection[];
  label: string;
}

export function PredictionOverlay({ source, filename, detections, label }: Props) {
  const [bounds, setBounds] = useState({ width: 0, height: 0 });
  const [missing, setMissing] = useState(false);
  return (
    <figure className="min-w-0 space-y-1" aria-label={label}>
      <figcaption className="text-xs text-slate-300">{label}</figcaption>
      {missing ? <p role="status" className="text-xs text-amber-300">Could not load this image preview.</p> : (
        <div className="relative inline-block max-w-full overflow-hidden rounded border border-slate-700 align-top">
          <img className="block max-h-96 max-w-full" src={source} alt={filename} onError={() => setMissing(true)}
            onLoad={({ currentTarget }) => setBounds({ width: currentTarget.naturalWidth, height: currentTarget.naturalHeight })} />
          {!!bounds.width && !!bounds.height && (
            <div className="pointer-events-none absolute inset-0" aria-hidden="true">
              {detections.map((detection, index) => {
                const { x, y, w, h } = detection.bbox;
                const left = Math.max(0, Math.min(bounds.width, x));
                const top = Math.max(0, Math.min(bounds.height, y));
                const right = Math.min(bounds.width, x + w);
                const bottom = Math.min(bounds.height, y + h);
                if (!(right > left && bottom > top)) return null;
                return (
                  <div key={index} data-testid="prediction-box" className="absolute border-2 border-emerald-300 bg-emerald-300/10"
                    style={{
                      left: `${left / bounds.width * 100}%`, top: `${top / bounds.height * 100}%`,
                      width: `${(right - left) / bounds.width * 100}%`, height: `${(bottom - top) / bounds.height * 100}%`,
                    }}>
                    <span className="absolute left-0 top-0 max-w-full truncate bg-emerald-950 px-1 text-[11px] font-medium text-emerald-100">
                      {detection.class_name} {Math.round(detection.confidence * 100)}%
                    </span>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
    </figure>
  );
}
