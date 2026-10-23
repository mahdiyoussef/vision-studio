import React from 'react';
import { TransformStep } from '@/api/augmentationApi';
import { Button } from '@/components/ui/button';
import { Trash2, ArrowUp, ArrowDown, Sliders } from 'lucide-react';

interface PipelineBuilderProps {
  pipeline: TransformStep[];
  onPipelineChange: (newPipeline: TransformStep[]) => void;
}

export const PipelineBuilder: React.FC<PipelineBuilderProps> = ({ pipeline, onPipelineChange }) => {
  const handleRemove = (index: number) => {
    const next = [...pipeline];
    next.splice(index, 1);
    onPipelineChange(next);
  };

  const handleMove = (index: number, direction: 'up' | 'down') => {
    const targetIdx = direction === 'up' ? index - 1 : index + 1;
    if (targetIdx < 0 || targetIdx >= pipeline.length) return;
    const next = [...pipeline];
    const temp = next[index];
    next[index] = next[targetIdx];
    next[targetIdx] = temp;
    onPipelineChange(next);
  };

  const handleParamChange = (index: number, paramKey: string, value: number) => {
    const next = [...pipeline];
    next[index] = {
      ...next[index],
      params: { ...next[index].params, [paramKey]: value },
    };
    onPipelineChange(next);
  };

  if (pipeline.length === 0) {
    return (
      <div className="p-8 text-center border border-dashed border-slate-800 rounded-lg text-slate-500 text-xs">
        <Sliders className="h-8 w-8 mx-auto mb-2 opacity-50" />
        No augmentation steps added yet. Add transforms from the catalog on the left to build your recipe pipeline.
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {pipeline.map((step, idx) => (
        <div
          key={idx}
          data-testid={`pipeline-step-${idx}`}
          className="p-3.5 bg-slate-900 border border-slate-800 rounded-lg space-y-3"
        >
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <span className="w-5 h-5 rounded-full bg-blue-600/20 text-blue-400 font-mono text-[11px] flex items-center justify-center font-bold border border-blue-500/30">
                {idx + 1}
              </span>
              <span className="text-xs font-bold text-slate-100">{step.name}</span>
            </div>

            <div className="flex items-center gap-1">
              <Button
                variant="ghost"
                size="sm"
                onClick={() => handleMove(idx, 'up')}
                disabled={idx === 0}
                className="h-7 w-7 p-0 text-slate-400 hover:text-slate-200"
              >
                <ArrowUp className="h-3.5 w-3.5" />
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => handleMove(idx, 'down')}
                disabled={idx === pipeline.length - 1}
                className="h-7 w-7 p-0 text-slate-400 hover:text-slate-200"
              >
                <ArrowDown className="h-3.5 w-3.5" />
              </Button>
              <Button
                variant="ghost"
                size="sm"
                data-testid={`btn-remove-step-${idx}`}
                onClick={() => handleRemove(idx)}
                className="h-7 w-7 p-0 text-slate-500 hover:text-rose-400"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </Button>
            </div>
          </div>

          {/* Parameter Inputs */}
          <div className="grid grid-cols-2 gap-3 pt-2 border-t border-slate-800/60 text-xs">
            <div className="space-y-1">
              <label className="text-[11px] text-slate-400">Probability (p): {step.params.p ?? 0.5}</label>
              <input
                type="range"
                min="0.1"
                max="1.0"
                step="0.1"
                value={step.params.p ?? 0.5}
                onChange={(e) => handleParamChange(idx, 'p', parseFloat(e.target.value))}
                className="w-full h-1 bg-slate-800 rounded appearance-none accent-blue-500"
              />
            </div>

            {step.params.brightness_limit !== undefined && (
              <div className="space-y-1">
                <label className="text-[11px] text-slate-400">Brightness: {step.params.brightness_limit}</label>
                <input
                  type="range"
                  min="0.05"
                  max="0.5"
                  step="0.05"
                  value={step.params.brightness_limit}
                  onChange={(e) => handleParamChange(idx, 'brightness_limit', parseFloat(e.target.value))}
                  className="w-full h-1 bg-slate-800 rounded appearance-none accent-blue-500"
                />
              </div>
            )}
          </div>
        </div>
      ))}
    </div>
  );
};
