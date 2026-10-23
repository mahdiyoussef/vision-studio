import React, { useState } from 'react';
import { Sparkles, X, Layers, Image as ImageIcon } from 'lucide-react';
import { explainModelPrediction, ExplainResponse } from '../../api/studioApi';

interface ExplainabilityModalProps {
  modelId: string;
  mediaId?: string;
  onClose: () => void;
}

export const ExplainabilityModal: React.FC<ExplainabilityModalProps> = ({
  modelId,
  mediaId,
  onClose,
}) => {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [layer, setLayer] = useState<string>('backbone.cv3');
  const [targetClass, setTargetClass] = useState<string>('vehicle');
  const [result, setResult] = useState<ExplainResponse | null>(null);
  const [opacity, setOpacity] = useState<number>(50);

  const handleCompute = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await explainModelPrediction(modelId, mediaId, targetClass, layer);
      setResult(data);
    } catch (err: any) {
      setError(err.message || 'Failed to compute Grad-CAM saliency map');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
      <div className="bg-slate-900 border border-slate-700 rounded-xl max-w-3xl w-full p-6 shadow-2xl flex flex-col max-h-[90vh]">
        {/* Header */}
        <div className="flex items-center justify-between pb-4 border-b border-slate-800">
          <div className="flex items-center gap-2">
            <Sparkles className="w-5 h-5 text-indigo-400" />
            <h2 className="text-lg font-semibold text-white">Grad-CAM Feature Explainability</h2>
          </div>
          <button
            onClick={onClose}
            className="p-1 rounded-lg hover:bg-slate-800 text-slate-400 hover:text-white"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Configuration Bar */}
        <div className="flex flex-wrap items-center gap-4 py-4 border-b border-slate-800">
          <div className="flex items-center gap-2">
            <Layers className="w-4 h-4 text-slate-400" />
            <span className="text-xs text-slate-300 font-medium">Target Layer:</span>
            <select
              value={layer}
              onChange={(e) => setLayer(e.target.value)}
              className="bg-slate-800 border border-slate-700 text-xs text-white rounded px-2.5 py-1.5 focus:outline-none focus:border-indigo-500"
            >
              <option value="backbone.cv3">backbone.cv3 (Features)</option>
              <option value="model.22">model.22 (Final Detect)</option>
              <option value="head.cv2">head.cv2 (Bounding Box)</option>
            </select>
          </div>

          <div className="flex items-center gap-2">
            <span className="text-xs text-slate-300 font-medium">Target Class:</span>
            <input
              type="text"
              value={targetClass}
              onChange={(e) => setTargetClass(e.target.value)}
              className="bg-slate-800 border border-slate-700 text-xs text-white rounded px-2.5 py-1.5 w-32 focus:outline-none focus:border-indigo-500"
              placeholder="e.g. vehicle"
            />
          </div>

          <button
            onClick={handleCompute}
            disabled={loading}
            className="ml-auto px-4 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-xs font-medium flex items-center gap-1.5 transition-colors"
          >
            {loading ? 'Computing...' : 'Generate Grad-CAM'}
          </button>
        </div>

        {/* Main Content Area */}
        <div className="flex-1 overflow-y-auto py-4 flex flex-col items-center justify-center">
          {error && (
            <div className="w-full p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-400 text-xs mb-4">
              {error}
            </div>
          )}

          {result ? (
            <div className="w-full flex flex-col items-center gap-4">
              <div className="relative border border-slate-700 rounded-lg overflow-hidden max-h-[420px] bg-black">
                <img
                  src={result.base64_overlay}
                  alt="Grad-CAM Saliency Overlay"
                  style={{ opacity: opacity / 100 }}
                  className="max-h-[400px] w-auto object-contain transition-opacity duration-150"
                />
              </div>

              {/* Slider & Metadata */}
              <div className="w-full flex items-center justify-between px-2 text-xs text-slate-400">
                <div className="flex items-center gap-2">
                  <span>Overlay Opacity:</span>
                  <input
                    type="range"
                    min="10"
                    max="100"
                    value={opacity}
                    onChange={(e) => setOpacity(Number(e.target.value))}
                    className="w-24 accent-indigo-500 cursor-pointer"
                  />
                  <span className="font-mono">{opacity}%</span>
                </div>
                <span>Resolution: {result.image_width} × {result.image_height} px</span>
                <span>Active Layer: <code className="text-indigo-400">{result.target_layer}</code></span>
              </div>
            </div>
          ) : (
            <div className="text-center py-12 text-slate-500">
              <ImageIcon className="w-12 h-12 mx-auto mb-2 opacity-40" />
              <p className="text-sm">Select a layer and click Generate Grad-CAM to visualize model feature activation.</p>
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
