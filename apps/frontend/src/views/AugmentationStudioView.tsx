import React, { useState, useEffect } from 'react';
import { TransformStep, PreviewResponse, createAugmentationRecipe, previewAugmentation } from '@/api/augmentationApi';
import { fetchProjectMedia } from '@/api/mediaApi';
import { TransformCatalog } from '@/components/augmentation/TransformCatalog';
import { PipelineBuilder } from '@/components/augmentation/PipelineBuilder';
import { BeforeAfterPreview } from '@/components/augmentation/BeforeAfterPreview';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '@/components/ui/dialog';
import { SlidersHorizontal, Eye, Save, Sparkles } from 'lucide-react';

interface AugmentationStudioViewProps {
  projectId?: string;
}

export const AugmentationStudioView: React.FC<AugmentationStudioViewProps> = ({ projectId }) => {
  const [pipeline, setPipeline] = useState<TransformStep[]>([
    { name: 'HorizontalFlip', params: { p: 1.0 } },
    { name: 'RandomBrightnessContrast', params: { p: 0.5, brightness_limit: 0.2 } },
  ]);

  const [previewData, setPreviewData] = useState<PreviewResponse | null>(null);
  const [isPreviewLoading, setIsPreviewLoading] = useState(false);
  const [recipeName, setRecipeName] = useState('');
  const [previewMediaId, setPreviewMediaId] = useState<string>('');
  const [mediaOptions, setMediaOptions] = useState<{ id: string; filename: string }[]>([]);

  useEffect(() => {
    if (!projectId) return;
    fetchProjectMedia(projectId).then((m) => {
      setMediaOptions(m.map((x) => ({ id: x.id, filename: x.filename })));
      if (m[0]) setPreviewMediaId(m[0].id);
    }).catch(() => {});
  }, [projectId]);

  const [isSaveModalOpen, setIsSaveModalOpen] = useState(false);
  const [isSaving, setIsSaving] = useState(false);

  const handleRunPreview = async () => {
    if (pipeline.length === 0) return;
    setIsPreviewLoading(true);
    try {
      const data = await previewAugmentation(pipeline, undefined, previewMediaId || undefined);
      setPreviewData(data);
    } catch (err) {
      console.error('Preview error:', err);
    } finally {
      setIsPreviewLoading(false);
    }
  };

  useEffect(() => {
    handleRunPreview();
  }, [pipeline]);

  const handleSaveRecipe = async () => {
    if (!recipeName.trim() || !projectId) return;
    setIsSaving(true);
    try {
      await createAugmentationRecipe(projectId, recipeName, pipeline);
      setIsSaveModalOpen(false);
      setRecipeName('');
      alert(`Recipe "${recipeName}" saved successfully!`);
    } catch (err: any) {
      alert(err.message || 'Failed to save recipe');
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="p-6 space-y-6 max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex justify-between items-center">
        <div>
          <h2 className="text-xl font-bold text-slate-100 flex items-center gap-2">
            <SlidersHorizontal className="h-5 w-5 text-blue-400" /> Augmentation & Filters Studio
          </h2>
          <p className="text-xs text-slate-400 mt-1">
            Build Albumentations transform recipes with live label-aware before/after image previews.
          </p>
        </div>

        <div className="flex gap-2">
          <Button
            data-testid="btn-preview-pipeline"
            size="sm"
            onClick={handleRunPreview}
            disabled={isPreviewLoading || pipeline.length === 0}
            className="bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-medium border border-slate-700"
          >
            <Eye className="h-4 w-4 mr-1.5" /> Preview Transform
          </Button>

          <Button
            data-testid="btn-open-save-recipe"
            size="sm"
            onClick={() => setIsSaveModalOpen(true)}
            disabled={pipeline.length === 0}
            className="bg-blue-600 hover:bg-blue-500 text-white font-medium text-xs shadow-sm shadow-blue-500/20"
          >
            <Save className="h-4 w-4 mr-1.5" /> Save Recipe
          </Button>
        </div>
      </div>

      {/* Main Studio Grid Layout */}
      <div className="grid grid-cols-12 gap-6">
        {/* Left Column: Catalog */}
        <div className="col-span-4 p-4 bg-slate-900/70 border border-slate-800 rounded-xl space-y-3">
          <h3 className="text-xs font-bold text-slate-200 uppercase tracking-wider">Transform Catalog</h3>
          <TransformCatalog onAddTransform={(step) => setPipeline([...pipeline, step])} />
        </div>

        {/* Center Column: Pipeline List */}
        <div className="col-span-4 p-4 bg-slate-900/70 border border-slate-800 rounded-xl space-y-3">
          <div className="flex justify-between items-center">
            <h3 className="text-xs font-bold text-slate-200 uppercase tracking-wider">Active Pipeline ({pipeline.length})</h3>
            {pipeline.length > 0 && (
              <button onClick={() => setPipeline([])} className="text-[11px] text-rose-400 hover:underline">
                Clear All
              </button>
            )}
          </div>
          <PipelineBuilder pipeline={pipeline} onPipelineChange={setPipeline} />
        </div>

        {/* Right Column: Live Before/After Preview */}
        <div className="col-span-4 p-4 bg-slate-900/70 border border-slate-800 rounded-xl space-y-3">
          <h3 className="text-xs font-bold text-slate-200 uppercase tracking-wider flex items-center gap-1.5">
            <Sparkles className="h-4 w-4 text-emerald-400" /> Label-Aware Preview
          </h3>
          {mediaOptions.length > 0 && (
            <select value={previewMediaId} onChange={(e) => { setPreviewMediaId(e.target.value); }}
              className="w-full bg-slate-950 border border-slate-800 text-xs h-8 rounded px-2 text-slate-200" data-testid="select-preview-media">
              <option value="">Synthetic sample</option>
              {mediaOptions.map((m) => <option key={m.id} value={m.id}>{m.filename}</option>)}
            </select>
          )}
          <BeforeAfterPreview previewData={previewData} isLoading={isPreviewLoading} />
        </div>
      </div>

      {/* Save Recipe Modal */}
      <Dialog open={isSaveModalOpen} onOpenChange={(open) => !open && setIsSaveModalOpen(false)}>
        <DialogContent className="max-w-md bg-slate-900 border-slate-800 text-slate-100">
          <DialogHeader className="space-y-2">
            <DialogTitle className="text-lg font-bold text-slate-100">Save Augmentation Recipe</DialogTitle>
            <DialogDescription className="text-xs text-slate-400">
              Save this Albumentations pipeline spec as a reusable recipe for your training runs.
            </DialogDescription>
          </DialogHeader>

          <div className="space-y-3 py-3">
            <label className="text-xs font-semibold text-slate-300">Recipe Name</label>
            <Input
              data-testid="input-recipe-name"
              placeholder="e.g., Heavy-Aug-v1"
              value={recipeName}
              onChange={(e) => setRecipeName(e.target.value)}
              className="bg-slate-950 border-slate-800 text-slate-200 text-xs"
            />
          </div>

          <DialogFooter className="flex justify-end gap-2 pt-3 border-t border-slate-800">
            <Button variant="ghost" size="sm" onClick={() => setIsSaveModalOpen(false)} className="text-slate-400 hover:bg-slate-800">
              Cancel
            </Button>
            <Button
              data-testid="btn-confirm-save-recipe"
              size="sm"
              onClick={handleSaveRecipe}
              disabled={isSaving || !recipeName.trim()}
              className="bg-blue-600 hover:bg-blue-500 text-white"
            >
              {isSaving ? 'Saving...' : 'Save Recipe'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
};
