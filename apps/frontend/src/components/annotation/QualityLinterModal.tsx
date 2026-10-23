import React, { useState } from 'react';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { AlertTriangle, CheckCircle, ShieldAlert, Sparkles, XCircle } from 'lucide-react';
import { LintReport, runLinter, dismissLintFlag } from '@/api/studioApi';

interface QualityLinterModalProps {
  projectId: string;
  isOpen: boolean;
  onClose: () => void;
}

export const QualityLinterModal: React.FC<QualityLinterModalProps> = ({
  projectId,
  isOpen,
  onClose,
}) => {
  const [report, setReport] = useState<LintReport | null>(null);
  const [isRunning, setIsRunning] = useState(false);

  const handleScan = async () => {
    setIsRunning(true);
    try {
      const data = await runLinter(projectId);
      setReport(data);
    } catch (err: any) {
      alert(err.message || 'Linter scan failed');
    } finally {
      setIsRunning(false);
    }
  };

  const handleDismiss = async (flagId: string) => {
    try {
      await dismissLintFlag(projectId, flagId);
      if (report) {
        setReport({
          ...report,
          flags: report.flags.filter((f) => f.id !== flagId),
          total_flags: Math.max(0, report.total_flags - 1),
        });
      }
    } catch (err: any) {
      alert(err.message || 'Failed to dismiss flag');
    }
  };

  const getSeverityBadge = (severity: string) => {
    if (severity === 'error') {
      return (
        <Badge variant="outline" className="bg-red-500/10 border-red-500/30 text-red-400 text-[10px]">
          <XCircle className="h-2.5 w-2.5 mr-1" /> Error
        </Badge>
      );
    }
    if (severity === 'warning') {
      return (
        <Badge variant="outline" className="bg-amber-500/10 border-amber-500/30 text-amber-400 text-[10px]">
          <AlertTriangle className="h-2.5 w-2.5 mr-1" /> Warning
        </Badge>
      );
    }
    return (
      <Badge variant="outline" className="bg-blue-500/10 border-blue-500/30 text-blue-400 text-[10px]">
        Info
      </Badge>
    );
  };

  return (
    <Dialog open={isOpen} onOpenChange={onClose}>
      <DialogContent className="max-w-2xl bg-slate-900 border border-slate-800 text-slate-100">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-base font-semibold">
            <ShieldAlert className="h-5 w-5 text-amber-400" />
            Annotation Quality Linter (F8)
          </DialogTitle>
          <DialogDescription className="text-xs text-slate-400">
            Automatically scan dataset for duplicates, border-clipped boxes, tiny degenerate noise, and aspect-ratio outliers.
          </DialogDescription>
        </DialogHeader>

        <div className="py-2">
          {!report ? (
            <div className="text-center py-8">
              <Button
                onClick={handleScan}
                disabled={isRunning}
                className="bg-amber-600 hover:bg-amber-500 text-white text-xs"
              >
                <Sparkles className="h-3.5 w-3.5 mr-1.5" />
                {isRunning ? 'Analyzing Annotations...' : 'Run Quality Scan'}
              </Button>
            </div>
          ) : (
            <div className="space-y-4">
              <div className="flex items-center justify-between p-3 bg-slate-950/60 rounded border border-slate-800 text-xs">
                <div>
                  <span className="text-slate-400">Scanned: </span>
                  <span className="font-semibold text-slate-200">{report.total_annotations_scanned} labels</span>
                </div>
                <div>
                  <span className="text-slate-400">Issues: </span>
                  <span className={`font-semibold ${report.total_flags > 0 ? 'text-amber-400' : 'text-emerald-400'}`}>
                    {report.total_flags} flags
                  </span>
                </div>
                <Button size="sm" variant="outline" onClick={handleScan} disabled={isRunning} className="text-xs h-7">
                  Re-scan
                </Button>
              </div>

              {report.flags.length === 0 ? (
                <div className="flex flex-col items-center justify-center py-6 text-emerald-400 text-xs gap-1.5">
                  <CheckCircle className="h-8 w-8 text-emerald-500" />
                  <span>All annotations pass quality lint checks! Zero defects detected.</span>
                </div>
              ) : (
                <div className="max-h-72 overflow-y-auto space-y-2 pr-1">
                  {report.flags.map((flag) => (
                    <div
                      key={flag.id}
                      className="p-2.5 rounded bg-slate-950/40 border border-slate-800/80 flex items-start justify-between gap-3 text-xs"
                    >
                      <div className="space-y-1">
                        <div className="flex items-center gap-2">
                          {getSeverityBadge(flag.severity)}
                          <span className="font-mono text-[11px] font-semibold text-slate-300">{flag.rule}</span>
                        </div>
                        <p className="text-slate-400 text-[11px] leading-relaxed">{flag.message}</p>
                      </div>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => handleDismiss(flag.id)}
                        className="text-[11px] text-slate-400 hover:text-slate-200 h-6 px-2"
                      >
                        Dismiss
                      </Button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        <DialogFooter>
          <Button variant="ghost" size="sm" onClick={onClose} className="text-xs text-slate-400">
            Close
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

