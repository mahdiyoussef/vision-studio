import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/shared/components/ui/dialog';
import React, { useState, useEffect } from 'react';
import { Download, Code, CheckCircle2, FileText } from 'lucide-react';
import { fetchEdgePresets, exportEdgePreset, EdgePreset, EdgeExportBundle } from '@/services/studioApi';

interface EdgeExportModalProps {
  modelId: string;
  onClose: () => void;
}

export const EdgeExportModal: React.FC<EdgeExportModalProps> = ({ modelId, onClose }) => {
  const [presets, setPresets] = useState<EdgePreset[]>([]);
  const [selectedPreset, setSelectedPreset] = useState<string>('jetson_orin');
  const [loading, setLoading] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [bundle, setBundle] = useState<EdgeExportBundle | null>(null);
  const [activeTab, setActiveTab] = useState<'readme' | 'code'>('readme');

  useEffect(() => {
    setLoading(true);
    fetchEdgePresets()
      .then((data) => {
        setPresets(data);
        if (data.length > 0) setSelectedPreset(data[0].preset_id);
      })
      .catch((err) => console.error(err))
      .finally(() => setLoading(false));
  }, []);

  const handleExport = async () => {
    setExporting(true);
    try {
      const res = await exportEdgePreset(modelId, selectedPreset);
      setBundle(res);
    } catch (err) {
      console.error(err);
    } finally {
      setExporting(false);
    }
  };

  return (
    <Dialog open onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogContent className="flex max-w-4xl flex-col">
        <DialogHeader>
          <DialogTitle>Edge Deployment Preset Generator</DialogTitle>
          <DialogDescription>Configure an export for your target device.</DialogDescription>
        </DialogHeader>

        {/* Content */}
        <div className="flex-1 overflow-y-auto py-4 space-y-6">
          {/* Target Hardware Grid */}
          <div>
            <label className="text-xs font-semibold text-slate-400 mb-2 block">
              Select Edge Accelerator
            </label>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              {presets.map((preset) => {
                const isSelected = selectedPreset === preset.preset_id;
                return (
                  <button
                    key={preset.preset_id}
                    onClick={() => {
                      setSelectedPreset(preset.preset_id);
                      setBundle(null);
                    }}
                    className={`p-3 rounded-xl border text-left flex flex-col justify-between transition-colors ${
                      isSelected
                        ? 'border-emerald-500 bg-emerald-500/10'
                        : 'border-slate-800 bg-slate-800/40 hover:border-slate-700'
                    }`}
                  >
                    <div>
                      <div className="text-xs font-semibold text-white mb-1">{preset.target_name}</div>
                      <div className="text-[11px] text-slate-400">Format: {preset.format.toUpperCase()}</div>
                    </div>
                    <div className="mt-2 text-[11px] text-emerald-400 font-mono">{preset.runtime}</div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Action Button */}
          <div className="flex justify-end">
            <button
              onClick={handleExport}
              disabled={exporting || loading}
              className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-primary-foreground text-xs font-medium flex items-center gap-2 transition-colors"
            >
              <Download className="w-4 h-4" />
              {exporting ? 'Generating Bundle...' : 'Generate Deployment Bundle'}
            </button>
          </div>

          {/* Output Preview */}
          {bundle && (
            <div className="border border-slate-800 rounded-xl overflow-hidden bg-slate-950">
              <div className="flex items-center justify-between px-4 py-2 bg-slate-900 border-b border-slate-800">
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => setActiveTab('readme')}
                    className={`px-3 py-1 text-xs rounded-md font-medium flex items-center gap-1.5 ${
                      activeTab === 'readme' ? 'bg-slate-800 text-white' : 'text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    <FileText className="w-3.5 h-3.5" /> deploy_README.md
                  </button>
                  <button
                    onClick={() => setActiveTab('code')}
                    className={`px-3 py-1 text-xs rounded-md font-medium flex items-center gap-1.5 ${
                      activeTab === 'code' ? 'bg-slate-800 text-white' : 'text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    <Code className="w-3.5 h-3.5" /> infer_sample.py
                  </button>
                </div>
                <div className={`flex items-center gap-1 text-xs ${bundle.bundle_status === 'ready' ? 'text-emerald-400' : 'text-amber-300'}`}>
                  <CheckCircle2 className="w-4 h-4" />
                  {bundle.bundle_status === 'ready' ? 'Runtime ready' : 'Runtime unavailable'}
                </div>
              </div>

              <div className="p-4 max-h-64 overflow-y-auto">
                <pre className="text-xs font-mono text-slate-300 whitespace-pre-wrap">
                  {activeTab === 'readme' ? bundle.readme_md : bundle.infer_script_py}
                </pre>
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="pt-4 border-t border-slate-800 flex justify-end">
          <button
            onClick={onClose}
            className="px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs font-medium transition-colors"
          >
            Close
          </button>
        </div>
      </DialogContent>
    </Dialog>
  );
};
