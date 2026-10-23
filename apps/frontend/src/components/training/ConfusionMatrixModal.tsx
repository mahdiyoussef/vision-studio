import React, { useEffect, useState } from 'react';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Table, BarChart3, TrendingUp } from 'lucide-react';
import { fetchConfusionMatrix, fetchPRCurve, ConfusionMatrixData } from '@/api/studioApi';

interface ConfusionMatrixModalProps {
  runId: string;
  runName: string;
  isOpen: boolean;
  onClose: () => void;
}

export const ConfusionMatrixModal: React.FC<ConfusionMatrixModalProps> = ({
  runId,
  runName,
  isOpen,
  onClose,
}) => {
  const [cmData, setCmData] = useState<ConfusionMatrixData | null>(null);
  const [selectedClass, setSelectedClass] = useState<string>('');
  const [prData, setPrData] = useState<{ class_name: string; auc: number; points: any[] } | null>(null);
  const [isLoading, setIsLoading] = useState(false);

  useEffect(() => {
    if (isOpen && runId) {
      setIsLoading(true);
      fetchConfusionMatrix(runId)
        .then((data) => {
          setCmData(data);
          if (data.classes.length > 0) {
            setSelectedClass(data.classes[0]);
          }
        })
        .catch((err) => console.error('Failed to load confusion matrix:', err))
        .finally(() => setIsLoading(false));
    }
  }, [isOpen, runId]);

  useEffect(() => {
    if (runId && selectedClass) {
      fetchPRCurve(runId, selectedClass)
        .then(setPrData)
        .catch((err) => console.error('Failed to load PR curve:', err));
    }
  }, [runId, selectedClass]);

  return (
    <Dialog open={isOpen} onOpenChange={onClose}>
      <DialogContent className="max-w-3xl bg-slate-900 border border-slate-800 text-slate-100">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-base font-semibold">
            <Table className="h-5 w-5 text-blue-400" />
            Confusion Matrix & PR Curves (F6) — {runName}
          </DialogTitle>
          <DialogDescription className="text-xs text-slate-400">
            Per-class multi-class confusion matrix, background FP/FN error breakdown, and Precision-Recall evaluation curves.
          </DialogDescription>
        </DialogHeader>

        {isLoading || !cmData ? (
          <div className="text-center py-12 text-xs text-slate-500">Loading evaluation metrics...</div>
        ) : (
          <div className="space-y-6 py-2">
            {/* Heatmap Grid */}
            <div className="space-y-2">
              <h4 className="text-xs font-semibold text-slate-300 flex items-center gap-1.5">
                <BarChart3 className="h-4 w-4 text-blue-400" /> Multi-Class Confusion Matrix (Predicted vs Actual)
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
                                  ? 'bg-blue-600/20 text-blue-300 border border-blue-500/30'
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
                  <TrendingUp className="h-4 w-4 text-emerald-400" /> Per-Class Precision-Recall Curve
                </h4>
                <div className="flex items-center gap-2">
                  <span className="text-xs text-slate-400">Class:</span>
                  <select
                    value={selectedClass}
                    onChange={(e) => setSelectedClass(e.target.value)}
                    className="bg-slate-900 border border-slate-700 text-slate-200 text-xs rounded px-2 py-1"
                  >
                    {cmData.classes.map((cls) => (
                      <option key={cls} value={cls}>
                        {cls}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {prData && (
                <div className="space-y-2">
                  <div className="flex items-center gap-3 text-xs">
                    <Badge variant="outline" className="bg-emerald-500/10 border-emerald-500/30 text-emerald-400">
                      Average Precision (AUC): {prData.auc.toFixed(3)}
                    </Badge>
                  </div>
                  <div className="p-2 bg-slate-900/60 rounded border border-slate-800 font-mono text-[11px] text-slate-400 max-h-36 overflow-y-auto">
                    <table className="w-full text-center">
                      <thead>
                        <tr className="text-slate-500 border-b border-slate-800">
                          <th className="p-1 text-left">Threshold Point</th>
                          <th className="p-1">Recall</th>
                          <th className="p-1">Precision</th>
                        </tr>
                      </thead>
                      <tbody>
                        {prData.points.map((pt, i) => (
                          <tr key={i} className="border-b border-slate-800/40">
                            <td className="p-1 text-left text-slate-500">#{i + 1}</td>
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
