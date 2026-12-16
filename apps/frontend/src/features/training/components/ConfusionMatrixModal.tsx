import React, { useEffect, useState } from 'react';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '@/shared/components/ui/dialog';
import { Button } from '@/shared/components/ui/button';
import { Badge } from '@/shared/components/ui/badge';
import { Table, BarChart3, TrendingUp } from 'lucide-react';
import { fetchConfusionMatrix, fetchPRCurve, fetchPredictionErrors, type ConfusionMatrixData, type PredictionErrors } from '@/services/studioApi';

interface ConfusionMatrixModalProps {
  runId: string;
  runName: string;
  isOpen: boolean;
  onClose: () => void;
  onOpenImage?: (mediaId: string) => void;
}

export const ConfusionMatrixModal: React.FC<ConfusionMatrixModalProps> = ({
  runId,
  runName,
  isOpen,
  onClose,
  onOpenImage,
}) => {
  const [cmData, setCmData] = useState<ConfusionMatrixData | null>(null);
  const [selectedClass, setSelectedClass] = useState<string>('');
  const [prData, setPrData] = useState<Awaited<ReturnType<typeof fetchPRCurve>> | null>(null);
  const [imageErrors, setImageErrors] = useState<PredictionErrors | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [evaluationError, setEvaluationError] = useState('');
  const [curveError, setCurveError] = useState('');

  useEffect(() => {
    if (isOpen && runId) {
      let active = true;
      setCmData(null);
      setImageErrors(null);
      setSelectedClass('');
      setPrData(null);
      setEvaluationError('');
      setIsLoading(true);
      Promise.all([fetchConfusionMatrix(runId), fetchPredictionErrors(runId)])
        .then(([data, errors]) => {
          if (!active) return;
          setCmData(data);
          setImageErrors(errors);
          setSelectedClass(data.curve_classes[0] ?? '');
        })
        .catch((err: unknown) => { if (active) setEvaluationError(err instanceof Error ? err.message : 'Evaluation unavailable.'); })
        .finally(() => { if (active) setIsLoading(false); });
      return () => { active = false; };
    }
    return undefined;
  }, [isOpen, runId]);

  useEffect(() => {
    setPrData(null);
    setCurveError('');
    if (isOpen && runId && selectedClass) {
      let active = true;
      fetchPRCurve(runId, selectedClass)
        .then((data) => { if (active) setPrData(data); })
        .catch((err: unknown) => { if (active) setCurveError(err instanceof Error ? err.message : 'Precision–recall curve unavailable.'); });
      return () => { active = false; };
    }
    return undefined;
  }, [isOpen, runId, selectedClass]);

  return (
    <Dialog open={isOpen} onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogContent className="max-h-[85vh] max-w-3xl overflow-y-auto bg-slate-900 border border-slate-800 text-slate-100">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-base font-semibold">
            <Table className="h-5 w-5 text-brand-400" />
            {cmData?.evaluation_split === 'holdout' ? 'Holdout results' : 'Validation results'} · {runName}
          </DialogTitle>
          <DialogDescription className="text-xs text-slate-400">
            Review detections against labels in the frozen {cmData?.evaluation_split === 'holdout' ? 'reserved holdout' : 'validation'} split.
            {cmData?.dataset_version_id && ` Dataset version ${cmData.dataset_version_id}.`}
          </DialogDescription>
        </DialogHeader>

        {evaluationError ? (
          <p role="alert" className="text-sm text-amber-300">{evaluationError}</p>
        ) : isLoading || !cmData ? (
          <div className="text-center py-12 text-xs text-slate-500">Loading evaluation metrics...</div>
        ) : (
          <div className="space-y-6 py-2">
            {/* Heatmap Grid */}
            <div className="space-y-2">
              <h4 className="text-xs font-semibold text-slate-300 flex items-center gap-1.5">
                <BarChart3 className="h-4 w-4 text-brand-400" /> Multi-Class Confusion Matrix (Predicted vs Actual)
              </h4>
              <div className="overflow-x-auto p-3 bg-slate-950 rounded-lg border border-slate-800">
                <table className="text-xs w-full text-center border-collapse">
                  <thead>
                    <tr>
                      <th className="p-1.5 text-left text-slate-400 font-medium">True \ Pred</th>
                      {cmData.classes.map((cls) => (
                        <th key={cls} className="p-1.5 text-slate-200 font-semibold font-mono">
                          {cls}
                        </th>
                      ))}
                      {cmData.background_col && (
                        <th className="p-1.5 text-amber-400/90 font-mono">BKG (FN)</th>
                      )}
                    </tr>
                  </thead>
                  <tbody>
                    {cmData.matrix.map((row, rIdx) => (
                      <tr key={cmData.classes[rIdx] || rIdx} className="border-t border-slate-800/80">
                        <td className="p-1.5 text-left font-semibold text-slate-300 font-mono">
                          {cmData.classes[rIdx]}
                        </td>
                        {row.map((val, cIdx) => {
                          const isDiag = rIdx === cIdx;
                          return (
                            <td
                              key={cIdx}
                              className={`p-1.5 font-mono font-medium ${
                                isDiag
                                  ? 'bg-brand-600/20 text-brand-300 border border-brand-500/30'
                                  : val > 0
                                  ? 'bg-red-500/10 text-red-300'
                                  : 'text-slate-500'
                              }`}
                            >
                              {val}
                            </td>
                          );
                        })}
                        {cmData.background_col && (
                          <td className="p-1.5 font-mono text-amber-400/80 bg-amber-500/5">
                            {cmData.background_col[rIdx] ?? 0}
                          </td>
                        )}
                      </tr>
                    ))}
                    {cmData.background_row && (
                      <tr className="border-t border-slate-800 bg-amber-500/5">
                        <td className="p-1.5 text-left font-semibold text-amber-400 font-mono">BKG (FP)</td>
                        {cmData.background_row.map((val, idx) => (
                          <td key={idx} className="p-1.5 font-mono text-amber-400/80">
                            {val}
                          </td>
                        ))}
                        <td className="p-1.5 font-mono text-slate-600">—</td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Per-Class PR Curve */}
            <div className="space-y-3 p-4 bg-slate-950 rounded-lg border border-slate-800">
              <div className="flex items-center justify-between">
                <h4 className="text-xs font-semibold text-slate-300 flex items-center gap-1.5">
                  <TrendingUp className="h-4 w-4 text-emerald-400" /> Precision–recall at IoU 0.50
                </h4>
                <label className="flex items-center gap-2 text-xs text-slate-400">
                  Class
                  <select
                    value={selectedClass}
                    onChange={(e) => setSelectedClass(e.target.value)}
                    className="bg-slate-900 border border-slate-700 text-slate-200 text-xs rounded px-2 py-1"
                  >
                    {cmData.curve_classes.map((cls) => (
                      <option key={cls} value={cls}>
                        {cls}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              {curveError && <p role="alert" className="text-xs text-amber-300">{curveError}</p>}
              {prData && (
                <div className="space-y-2">
                  <div className="flex items-center gap-3 text-xs">
                    <Badge variant="outline" className="bg-emerald-500/10 border-emerald-500/30 text-emerald-400">
                      Average precision {prData.auc.toFixed(3)}
                    </Badge>
                  </div>
                  <div className="p-2 bg-slate-900/60 rounded border border-slate-800 font-mono text-[11px] text-slate-400 max-h-36 overflow-y-auto">
                    <table className="w-full text-center">
                      <thead>
                        <tr className="text-slate-500 border-b border-slate-800">
                          <th className="p-1">Recall</th>
                          <th className="p-1">Precision</th>
                        </tr>
                      </thead>
                      <tbody>
                        {prData.points.map((pt, i) => (
                          <tr key={i} className="border-b border-slate-800/40">
                            <td className="p-1 text-slate-300 font-semibold">{pt.recall.toFixed(2)}</td>
                            <td className="p-1 text-emerald-400 font-semibold">{pt.precision.toFixed(2)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>

            {imageErrors && (
              <section aria-label="Images with prediction errors" className="space-y-2">
                <h4 className="text-sm font-semibold">Images with prediction errors ({imageErrors.images.length})</h4>
                <p className="text-xs text-slate-400">
                  Confidence ≥ {imageErrors.confidence_threshold.toFixed(2)} · IoU ≥ {imageErrors.iou_threshold.toFixed(2)}.
                  Review counts come from the frozen snapshot.
                </p>
                {imageErrors.images.length === 0 && <p className="text-xs text-slate-400">No errors at these thresholds.</p>}
                <ul className="max-h-56 space-y-1 overflow-y-auto">
                  {imageErrors.images.map((image) => (
                    <li key={image.image_id} className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-800 bg-slate-950 p-2 text-xs">
                      <div>
                        <p className="font-semibold">{image.filename}</p>
                        {Object.entries(image.false_positives).map(([name, count]) => <p key={name} className="text-amber-300">False positives · {name} ({count})</p>)}
                        {Object.entries(image.misses).map(([name, count]) => <p key={name} className="text-rose-300">Misses · {name} ({count})</p>)}
                      </div>
                      {image.media_id && onOpenImage && (
                        <Button size="sm" variant="outline" aria-label={`Open ${image.filename} in labeling`} onClick={() => {
                          onClose();
                          onOpenImage(image.media_id!);
                        }}>Open in labeling</Button>
                      )}
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </div>
        )}

        <DialogFooter>
          <Button variant="ghost" size="sm" onClick={onClose} className="text-xs text-slate-400">
            Close
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};
