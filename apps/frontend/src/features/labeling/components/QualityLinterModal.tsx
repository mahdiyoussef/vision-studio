import React, { useState } from 'react';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '@/shared/components/ui/dialog';
import { Button } from '@/shared/components/ui/button';
import { Badge } from '@/shared/components/ui/badge';
import { AlertTriangle, CheckCircle, ShieldAlert, ScanLine, XCircle } from 'lucide-react';
import { LintReport, runLinter, dismissLintFlag } from '@/services/studioApi';

interface QualityLinterModalProps {
  projectId: string;
  isOpen: boolean;
  onClose: () => void;
  onOpenIssue?: (mediaId: string, annotationId?: string) => void;
}

export const QualityLinterModal: React.FC<QualityLinterModalProps> = ({
  projectId,
  isOpen,
  onClose,
  onOpenIssue,
}) => {
  const [report, setReport] = useState<LintReport | null>(null);
  const [isRunning, setIsRunning] = useState(false);
  const [dismissing, setDismissing] = useState('');
  const [reason, setReason] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  const handleScan = async () => {
    setIsRunning(true);
    setError('');
    try {
      const data = await runLinter(projectId);
      setReport(data);
    } catch (err: any) {
      setError(err.message || 'Linter scan failed');
    } finally {
      setIsRunning(false);
    }
  };

  const handleDismiss = async (flagId: string) => {
    setSaving(true);
    setError('');
    try {
      await dismissLintFlag(projectId, flagId, reason.trim());
      if (report) {
        setReport({
          ...report,
          flags: report.flags.filter((f) => f.id !== flagId),
          total_flags: Math.max(0, report.total_flags - 1),
          dismissed_count: (report.dismissed_count ?? 0) + 1,
        });
      }
    } catch (err: any) {
      setError(err.message || 'Failed to dismiss flag');
      return;
    } finally {
      setSaving(false);
    }
    setDismissing('');
    setReason('');
  };

  const getSeverityBadge = (severity: string) => {
    if (severity === 'error') {
      return (
        <Badge variant="outline" className="bg-red-500/10 border-red-500/30 text-red-400 text-[11px]">
          <XCircle className="h-2.5 w-2.5 mr-1" /> Error
        </Badge>
      );
    }
    if (severity === 'warning') {
      return (
        <Badge variant="outline" className="bg-amber-500/10 border-amber-500/30 text-amber-400 text-[11px]">
          <AlertTriangle className="h-2.5 w-2.5 mr-1" /> Warning
        </Badge>
      );
    }
    return (
      <Badge variant="outline" className="bg-brand-500/10 border-brand-500/30 text-brand-400 text-[11px]">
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
            Scan task-specific geometry, duplicates, border-clipped boxes, tiny noise, and GeoAI CRS assumptions. Open an affected item or dismiss with a reason.
          </DialogDescription>
        </DialogHeader>

        <div className="py-2">
          {!report ? (
            <div className="text-center py-8">
              <Button
                onClick={handleScan}
                disabled={isRunning}
                className="bg-amber-600 hover:bg-amber-500 text-primary-foreground text-xs"
              >
                <ScanLine className="h-3.5 w-3.5 mr-1.5" />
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

              {!!report.dismissed_count && <p className="text-xs text-slate-400">{report.dismissed_count} documented dismissals for matching issues</p>}
              {report.flags.length === 0 ? (
                <div className="flex flex-col items-center justify-center py-6 text-emerald-400 text-xs gap-1.5">
                  <CheckCircle className="h-8 w-8 text-emerald-500" />
                  <span>No active annotation flags.</span>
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
                          <span className="font-mono text-[11px] font-semibold text-slate-300">{flag.rule} · v{flag.rule_version ?? 1}</span>
                        </div>
                        <p className="text-slate-400 text-[11px] leading-relaxed">{flag.message}</p>
                      </div>
                      <div className="space-y-2 shrink-0">
                        {onOpenIssue && <Button size="sm" variant="outline" onClick={() => onOpenIssue(flag.media_id, flag.annotation_id)}>Open annotation</Button>}
                        {dismissing === flag.id ? (
                          <form className="space-y-1" onSubmit={(event) => { event.preventDefault(); if (reason.trim()) void handleDismiss(flag.id); }}>
                            <label className="block">Dismissal reason
                              <input value={reason} maxLength={1000} onChange={(event) => setReason(event.target.value)}
                                className="block rounded border border-slate-700 bg-slate-950 p-1" required />
                            </label>
                            <Button size="sm" type="submit" disabled={saving || !reason.trim()}>Save dismissal</Button>
                            <Button size="sm" type="button" variant="ghost" disabled={saving} onClick={() => setDismissing('')}>Cancel</Button>
                          </form>
                        ) : <Button size="sm" variant="ghost" onClick={() => { setDismissing(flag.id); setReason(''); }}>Dismiss</Button>}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        {!!report?.similar_images?.length && (
          <section className="space-y-2 text-xs" aria-label="Visually similar images">
            <h3 className="font-semibold">Visually similar images</h3>
            <ul className="max-h-32 space-y-1 overflow-y-auto">
              {report.similar_images.map((pair) => (
                <li key={`${pair.first_media_id}:${pair.second_media_id}`} className="flex flex-wrap items-center gap-2">
                  <button type="button" className="text-brand-300 underline" disabled={!onOpenIssue} onClick={() => onOpenIssue?.(pair.first_media_id)}>{pair.first_filename}</button>
                  <span>resembles</span>
                  <button type="button" className="text-brand-300 underline" disabled={!onOpenIssue} onClick={() => onOpenIssue?.(pair.second_media_id)}>{pair.second_filename}</button>
                </li>
              ))}
            </ul>
          </section>
        )}
        {error && <p role="alert" className="text-xs text-rose-300">{error}</p>}

        <DialogFooter>
          <Button variant="ghost" size="sm" onClick={onClose} className="text-xs text-slate-400">
            Close
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

