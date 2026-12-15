import React, { useEffect, useState } from 'react';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '@/shared/components/ui/dialog';
import { Button } from '@/shared/components/ui/button';
import { Badge } from '@/shared/components/ui/badge';
import { GitCompare, PlusCircle, Tag } from 'lucide-react';
import { diffDatasetVersions, DatasetDiffResponse } from '@/services/studioApi';

interface DatasetDiffModalProps {
  v1Id: string;
  v2Id: string;
  isOpen: boolean;
  onClose: () => void;
  onOpenImage?: (mediaId: string, annotationId?: string) => void;
}

export const DatasetDiffModal: React.FC<DatasetDiffModalProps> = ({
  v1Id,
  v2Id,
  isOpen,
  onClose,
  onOpenImage,
}) => {
  const [diff, setDiff] = useState<DatasetDiffResponse | null>(null);
  const [isLoading, setIsLoading] = useState(false);

  useEffect(() => {
    if (isOpen && v1Id && v2Id) {
      setIsLoading(true);
      diffDatasetVersions(v1Id, v2Id)
        .then(setDiff)
        .catch((err) => console.error('Failed to load dataset diff:', err))
        .finally(() => setIsLoading(false));
    }
  }, [isOpen, v1Id, v2Id]);

  return (
    <Dialog open={isOpen} onOpenChange={onClose}>
      <DialogContent className="max-w-2xl bg-slate-900 border border-slate-800 text-slate-100">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-base font-semibold">
            <GitCompare className="h-5 w-5 text-amber-400" />
            Dataset Semantic Diff (F3) — v{diff?.v1_version ?? '?'} vs v{diff?.v2_version ?? '?'}
          </DialogTitle>
          <DialogDescription className="text-xs text-slate-400">
            Semantic breakdown of added/removed images and annotation distribution shifts between snapshots.
          </DialogDescription>
        </DialogHeader>

        {isLoading || !diff ? (
          <div className="text-center py-8 text-xs text-slate-500">Computing dataset diff...</div>
        ) : (
          <div className="space-y-4 py-2">
            {/* Summary Counters */}
            <div className="grid grid-cols-3 gap-3 text-center">
              <div className="p-2.5 bg-slate-950 rounded border border-slate-800">
                <span className="text-[11px] text-slate-400 block uppercase font-medium">Added Images</span>
                <span className="text-sm font-semibold text-emerald-400">+{diff.added_images.length}</span>
              </div>
              <div className="p-2.5 bg-slate-950 rounded border border-slate-800">
                <span className="text-[11px] text-slate-400 block uppercase font-medium">Removed Images</span>
                <span className="text-sm font-semibold text-red-400">-{diff.removed_images.length}</span>
              </div>
              <div className="p-2.5 bg-slate-950 rounded border border-slate-800">
                <span className="text-[11px] text-slate-400 block uppercase font-medium">Net Label Delta</span>
                <span className={`text-sm font-semibold ${diff.annotations_delta >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
                  {diff.annotations_delta >= 0 ? `+${diff.annotations_delta}` : diff.annotations_delta}
                </span>
              </div>
            </div>

            {/* Per-Class Deltas */}
            <div className="space-y-2 p-3 bg-slate-950 rounded-lg border border-slate-800">
              <h4 className="text-xs font-semibold text-slate-300 flex items-center gap-1.5">
                <Tag className="h-3.5 w-3.5 text-brand-400" /> Per-Class Label Distribution Shift
              </h4>
              <div className="grid grid-cols-2 gap-2 text-xs">
                {Object.entries(diff.class_distribution_deltas).map(([cls, delta]) => (
                  <div key={cls} className="flex items-center justify-between p-2 rounded bg-slate-900 border border-slate-800">
                    <span className="font-mono text-slate-300 font-medium">{cls}</span>
                    <Badge variant="outline" className={`font-mono text-xs ${delta > 0 ? 'text-emerald-400 border-emerald-500/30' : delta < 0 ? 'text-red-400 border-red-500/30' : 'text-slate-500'}`}>
                      {delta > 0 ? `+${delta}` : delta}
                    </Badge>
                  </div>
                ))}
              </div>
            </div>

            {!!diff.changed_images?.length && (
              <div className="space-y-2">
                <h4 className="text-xs font-semibold text-slate-200">Changed images and labels</h4>
                <ul className="max-h-48 space-y-2 overflow-y-auto">
                  {diff.changed_images.map((image) => (
                    <li key={image.media_id} className="space-y-1 rounded border border-slate-800 p-2 text-xs">
                      {onOpenImage && image.available_in_newer_version
                        ? <button type="button" className="text-brand-300 underline" onClick={() => onOpenImage(image.media_id)}>{image.filename}</button>
                        : <span className="font-medium">{image.filename}</span>}
                      {image.reasons.length > 0 && <p className="text-slate-400">{image.reasons.join(' · ')}</p>}
                      <ul className="space-y-1 pl-3">
                        {image.annotations.map((annotation) => (
                          <li key={annotation.id}>
                            {onOpenImage && image.available_in_newer_version && annotation.change !== 'removed'
                              ? <button type="button" className="text-brand-300 underline" onClick={() => onOpenImage(image.media_id, annotation.id)}>
                                  {annotation.label} · {annotation.change} · {annotation.id.slice(0, 8)}
                                </button>
                              : <span>{annotation.label} · {annotation.change} · {annotation.id.slice(0, 8)}</span>}
                          </li>
                        ))}
                      </ul>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {/* Added/Removed File Lists */}
            {diff.added_images.length > 0 && (
              <div className="space-y-1">
                <span className="text-[11px] font-semibold text-emerald-400 flex items-center gap-1">
                  <PlusCircle className="h-3 w-3" /> Added Files ({diff.added_images.length})
                </span>
                <div className="max-h-24 overflow-y-auto font-mono text-[11px] text-slate-400 bg-slate-950 p-2 rounded border border-slate-800">
                  {diff.added_images.slice(0, 10).map((f) => (
                    <div key={f} className="truncate">{f}</div>
                  ))}
                  {diff.added_images.length > 10 && <div className="text-slate-600">...and {diff.added_images.length - 10} more</div>}
                </div>
              </div>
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
