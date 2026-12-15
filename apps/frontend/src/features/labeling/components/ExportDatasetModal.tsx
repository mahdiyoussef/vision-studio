import React, { useState } from 'react';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '@/shared/components/ui/dialog';
import { Button } from '@/shared/components/ui/button';
import { exportDataset } from '@/features/media/api/mediaApi';
import { Download, FileJson, Package } from 'lucide-react';

interface ExportDatasetModalProps {
  projectId: string;
  projectName: string;
  isOpen: boolean;
  onClose: () => void;
}

export const ExportDatasetModal: React.FC<ExportDatasetModalProps> = ({
  projectId,
  projectName,
  isOpen,
  onClose,
}) => {
  const [format, setFormat] = useState<'coco' | 'yolo'>('coco');
  const [trainRatio, setTrainRatio] = useState<number>(0.8);
  const [isExporting, setIsExporting] = useState(false);

  const handleExport = async () => {
    setIsExporting(true);
    try {
      const res = await exportDataset(projectId, format, trainRatio);
      if (format === 'coco') {
        const jsonStr = JSON.stringify(res, null, 2);
        const blob = new Blob([jsonStr], { type: 'application/json' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `${projectName.replace(/\s+/g, '_')}_COCO.json`;
        a.click();
        URL.revokeObjectURL(url);
      } else {
        const url = URL.createObjectURL(res);
        const a = document.createElement('a');
        a.href = url;
        a.download = `${projectName.replace(/\s+/g, '_')}_YOLO.zip`;
        a.click();
        URL.revokeObjectURL(url);
      }
      onClose();
    } catch (err) {
      console.error('Export failed:', err);
    } finally {
      setIsExporting(false);
    }
  };

  const valRatio = Math.round((1 - trainRatio) * 100);
  const trainRatioPct = Math.round(trainRatio * 100);

  return (
    <Dialog open={isOpen} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-w-md bg-slate-900 border-slate-800 text-slate-100">
        <DialogHeader className="space-y-2">
          <DialogTitle className="text-lg font-semibold text-slate-100 flex items-center gap-2">
            <Download className="h-5 w-5 text-brand-400" /> Export Labeled Dataset
          </DialogTitle>
          <DialogDescription className="text-xs text-slate-400">
            Package media assets and annotations into standard computer vision dataset formats.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4 py-3">
          <div className="space-y-2">
            <label className="text-xs font-semibold text-slate-300">Format Standard</label>
            <div className="grid grid-cols-2 gap-3">
              <button
                type="button"
                onClick={() => setFormat('coco')}
                data-testid="export-format-coco"
                className={`p-3 rounded-lg border text-left flex items-start gap-2.5 transition-colors ${
                  format === 'coco'
                    ? 'bg-brand-600/10 border-brand-500/50 text-brand-400 ring-1 ring-brand-500/30'
                    : 'bg-slate-950/60 border-slate-800 text-slate-400 hover:bg-slate-800/50'
                }`}
              >
                <FileJson className="h-5 w-5 mt-0.5" />
                <div>
                  <div className="text-xs font-semibold text-slate-200">COCO JSON</div>
                  <div className="text-[11px] text-slate-400 mt-0.5">Single JSON schema with bboxes & polygons</div>
                </div>
              </button>

              <button
                type="button"
                onClick={() => setFormat('yolo')}
                data-testid="export-format-yolo"
                className={`p-3 rounded-lg border text-left flex items-start gap-2.5 transition-colors ${
                  format === 'yolo'
                    ? 'bg-emerald-600/10 border-emerald-500/50 text-emerald-400 ring-1 ring-emerald-500/30'
                    : 'bg-slate-950/60 border-slate-800 text-slate-400 hover:bg-slate-800/50'
                }`}
              >
                <Package className="h-5 w-5 mt-0.5" />
                <div>
                  <div className="text-xs font-semibold text-slate-200">YOLO Package</div>
                  <div className="text-[11px] text-slate-400 mt-0.5">Zip with train/val txt & data.yaml</div>
                </div>
              </button>
            </div>
          </div>

          <div className="space-y-2 pt-2 border-t border-slate-800">
            <div className="flex justify-between items-center text-xs">
              <label className="font-semibold text-slate-300">Train / Val Split Ratio</label>
              <span className="font-mono text-slate-400">
                {trainRatioPct}% Train / {valRatio}% Val
              </span>
            </div>

            <input
              type="range"
              min="0.5"
              max="0.95"
              step="0.05"
              value={trainRatio}
              onChange={(e) => setTrainRatio(parseFloat(e.target.value))}
              className="w-full h-1.5 bg-slate-800 rounded-lg appearance-none cursor-pointer accent-brand-500"
            />
          </div>
        </div>

        <DialogFooter className="flex justify-end gap-2 pt-3 border-t border-slate-800">
          <Button variant="ghost" size="sm" onClick={onClose} className="text-slate-400 hover:bg-slate-800">
            Cancel
          </Button>
          <Button
            data-testid="btn-confirm-export"
            size="sm"
            onClick={handleExport}
            disabled={isExporting}
            className="bg-brand-600 hover:bg-brand-500 text-primary-foreground"
          >
            {isExporting ? 'Packaging...' : 'Download Export'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};
