import React, { useState, useEffect } from 'react';
import { TransformStep, PreviewResponse, createAugmentationRecipe, previewAugmentation, fetchAugmentationRecipes, type AugmentationRecipe } from '@/features/augmentation/api/augmentationApi';
import { fetchProjectMedia } from '@/features/media/api/mediaApi';
import { TransformCatalog } from '@/features/augmentation/components/TransformCatalog';
import { PipelineBuilder } from '@/features/augmentation/components/PipelineBuilder';
import { BatchPreviewPanel } from '@/features/augmentation/components/BatchPreviewPanel';
import { BeforeAfterPreview } from '@/features/augmentation/components/BeforeAfterPreview';
import { Button } from '@/shared/components/ui/button';
import { WorkspaceHeading } from '@/shared/components/WorkspaceHeading';
import { Input } from '@/shared/components/ui/input';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from '@/shared/components/ui/dialog';
import { Eye, Save } from 'lucide-react';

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
  const [recipes, setRecipes] = useState<AugmentationRecipe[]>([]);
  const [recipeName, setRecipeName] = useState('');
  const [previewMediaId, setPreviewMediaId] = useState<string>('');
  const [mediaOptions, setMediaOptions] = useState<{ id: string; filename: string }[]>([]);
  const [loadErrors, setLoadErrors] = useState<string[]>([]);
  const [previewError, setPreviewError] = useState('');
  const [saveError, setSaveError] = useState('');
  const [notice, setNotice] = useState('');
  const [previewRevision, setPreviewRevision] = useState(0);

  useEffect(() => {
    setLoadErrors([]);
    setRecipes([]);
    setMediaOptions([]);
    setPreviewMediaId('');
    if (!projectId) return;
    let active = true;
    const report = (error: unknown, fallback: string) => {
      if (active) setLoadErrors((errors) => [...errors, error instanceof Error ? error.message : fallback]);
    };
    fetchAugmentationRecipes(projectId).then((items) => {
      if (active) setRecipes(items);
    }).catch((error: unknown) => report(error, 'Could not load augmentation recipes.'));
    fetchProjectMedia(projectId).then((m) => {
      if (!active) return;
      setMediaOptions(m.map((x) => ({ id: x.id, filename: x.filename })));
      if (m[0]) setPreviewMediaId(m[0].id);
    }).catch((error: unknown) => report(error, 'Could not load preview images.'));
    return () => { active = false; };
  }, [projectId]);

  const [isSaveModalOpen, setIsSaveModalOpen] = useState(false);
  const [isSaving, setIsSaving] = useState(false);

  useEffect(() => {
    setPreviewData(null);
    setPreviewError('');
    setIsPreviewLoading(pipeline.length > 0);
    if (pipeline.length === 0) return;
    const controller = new AbortController();
    void previewAugmentation(pipeline, undefined, previewMediaId || undefined, controller.signal)
      .then((data) => { if (!controller.signal.aborted) setPreviewData(data); })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setPreviewError(error instanceof Error ? error.message : 'Could not preview these transforms.');
      })
      .finally(() => { if (!controller.signal.aborted) setIsPreviewLoading(false); });
    return () => controller.abort();
  }, [pipeline, previewMediaId, previewRevision]);

  const handleSaveRecipe = async () => {
    if (!recipeName.trim() || !projectId || isSaving) return;
    setSaveError('');
    setNotice('');
    setIsSaving(true);
    try {
      const saved = await createAugmentationRecipe(projectId, recipeName, pipeline);
      setRecipes((current) => [...current, saved]);
      setIsSaveModalOpen(false);
      setRecipeName('');
      setNotice(`Recipe “${saved.name}” saved.`);
    } catch (error) {
      setSaveError(error instanceof Error ? error.message : 'Could not save the recipe.');
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="workspace-page">
      <WorkspaceHeading title="Augmentation" description="Build a recipe and see how each transform changes the image and its labels." actions={
        <>
          <Button
            data-testid="btn-preview-pipeline"
            variant="outline"
            onClick={() => setPreviewRevision((revision) => revision + 1)}
            disabled={isPreviewLoading || pipeline.length === 0}
          >
            <Eye size={16} aria-hidden="true" /> Preview Transform
          </Button>

          <Button
            data-testid="btn-open-save-recipe"
            onClick={() => { setSaveError(''); setIsSaveModalOpen(true); }}
            disabled={pipeline.length === 0 || !projectId}
          >
            <Save size={16} aria-hidden="true" /> Save Recipe
          </Button>
        </>
      } />

      <div className="augmentation-grid">
        <section className="panel augmentation-catalog space-y-3">
          <h2 className="panel-title">Transform catalog</h2>
          <TransformCatalog onAddTransform={(step) => setPipeline([...pipeline, step])} />
        </section>

        <section className="panel augmentation-pipeline space-y-3">
          <div className="flex justify-between items-center">
            <h2 className="panel-title">Pipeline <span className="text-xs text-slate-400">({pipeline.length})</span></h2>
            {pipeline.length > 0 && (
              <button onClick={() => setPipeline([])} className="text-[11px] text-rose-400 hover:underline">
                Clear all
              </button>
            )}
          </div>
          <PipelineBuilder pipeline={pipeline} onPipelineChange={setPipeline} />
        </section>

        <section className="panel augmentation-preview space-y-3">
          <h2 className="panel-title">Image comparison</h2>
          {mediaOptions.length > 0 && (
            <select aria-label="Preview image" value={previewMediaId} onChange={(e) => { setPreviewMediaId(e.target.value); }}
              className="w-full bg-slate-950 border border-slate-800 text-xs h-8 rounded px-2 text-slate-200" data-testid="select-preview-media">
              <option value="">Synthetic sample</option>
              {mediaOptions.map((m) => <option key={m.id} value={m.id}>{m.filename}</option>)}
            </select>
          )}
          {previewError
            ? <p role="alert" className="text-xs text-rose-300">{previewError}</p>
            : <BeforeAfterPreview previewData={previewData} isLoading={isPreviewLoading} />}
        </section>
      </div>

      {loadErrors.length > 0 && <p role="alert" className="text-xs text-rose-300">{loadErrors.join(' ')}</p>}
      {notice && <p role="status" className="text-xs text-emerald-300">{notice}</p>}
      <div className="mt-5"><BatchPreviewPanel recipes={recipes} /></div>

      {/* Save Recipe Modal */}
      <Dialog open={isSaveModalOpen} onOpenChange={(open) => !open && setIsSaveModalOpen(false)}>
        <DialogContent className="max-w-md bg-slate-900 border-slate-800 text-slate-100">
          <DialogHeader className="space-y-2">
            <DialogTitle className="text-lg font-semibold text-slate-100">Save Augmentation Recipe</DialogTitle>
            <DialogDescription className="text-xs text-slate-400">
              Save this Albumentations pipeline spec as a reusable recipe for your training runs.
            </DialogDescription>
          </DialogHeader>

          <div className="space-y-3 py-3">
            <label htmlFor="recipe-name" className="text-xs font-semibold text-slate-300">Recipe Name</label>
            <Input
              id="recipe-name"
              data-testid="input-recipe-name"
              placeholder="e.g., Heavy-Aug-v1"
              value={recipeName}
              onChange={(e) => { setRecipeName(e.target.value); setSaveError(''); }}
              maxLength={100}
              className="bg-slate-950 border-slate-800 text-slate-200 text-xs"
            />
            {saveError && <p role="alert" className="text-xs text-rose-300">{saveError}</p>}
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
              className="bg-brand-600 hover:bg-brand-500 text-primary-foreground"
            >
              {isSaving ? 'Saving...' : 'Save Recipe'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
};
