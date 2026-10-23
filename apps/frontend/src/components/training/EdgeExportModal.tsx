import React, { useState, useEffect } from 'react';
import { Cpu, X, Download, Code, CheckCircle2, FileText } from 'lucide-react';
import { fetchEdgePresets, exportEdgePreset, EdgePreset, EdgeExportBundle } from '../../api/studioApi';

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
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
      <div className="bg-slate-900 border border-slate-700 rounded-xl max-w-4xl w-full p-6 shadow-2xl flex flex-col max-h-[90vh]">
        {/* Header */}
        <div className="flex items-center justify-between pb-4 border-b border-slate-800">
          <div className="flex items-center gap-2">
            <Cpu className="w-5 h-5 text-emerald-400" />
            <h2 className="text-lg font-semibold text-white">Edge Deployment Preset Generator</h2>
          </div>
          <button
            onClick={onClose}
            className="p-1 rounded-lg hover:bg-slate-800 text-slate-400 hover:text-white"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Content */}
        <div className="flex-1 overflow-y-auto py-4 space-y-6">
          {/* Target Hardware Grid */}
          <div>
            <label className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-2 block">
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
                    className={`p-3 rounded-xl border text-left flex flex-col justify-between transition-all ${
                      isSelected
                        ? 'border-emerald-500 bg-emerald-500/10 shadow-lg shadow-emerald-500/10'
                        : 'border-slate-800 bg-slate-800/40 hover:border-slate-700'
                    }`}
                  >
                    <div>
                      <div className="text-xs font-semibold text-white mb-1">{preset.target_name}</div>
                      <div className="text-[11px] text-slate-400">Format: {preset.format.toUpperCase()}</div>
                    </div>
                    <div className="mt-2 text-[10px] text-emerald-400 font-mono">{preset.runtime}</div>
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
              className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-xs font-medium flex items-center gap-2 transition-colors shadow-lg shadow-emerald-600/20"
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
                <div className="flex items-center gap-1 text-xs text-emerald-400">
                  <CheckCircle2 className="w-4 h-4" /> Bundle Ready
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
      </div>
    </div>
  );
};
