import { useState } from 'react';
import type { AugmentationRecipe } from '@/features/augmentation/api/augmentationApi';
import { batchPreviewAugmentation, type BatchAugmentationReport } from '@/services/studioApi';
import { Button } from '@/shared/components/ui/button';

export function BatchPreviewPanel({ recipes }: { recipes: AugmentationRecipe[] }) {
  const [recipeId, setRecipeId] = useState('');
  const [seed, setSeed] = useState('0');
  const [report, setReport] = useState<BatchAugmentationReport>();
  const [error, setError] = useState('');
  const [working, setWorking] = useState(false);
  const valid = /^\d+$/.test(seed) && Number(seed) <= 0xffffffff;

  if (!recipes.length) return null;

  const preview = async () => {
    if (!recipeId || !valid || working) return;
    setWorking(true);
    setError('');
    setReport(undefined);
    try { setReport(await batchPreviewAugmentation(recipeId, 8, Number(seed))); }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not preview the saved recipe.'); }
    finally { setWorking(false); }
  };

  return (
    <section aria-labelledby="batch-preview-heading" className="space-y-3 rounded-lg border border-slate-800 bg-slate-900 p-4 text-xs text-slate-300">
      <h3 id="batch-preview-heading" className="font-semibold text-slate-100">Batch augmentation preview</h3>
      <form className="flex flex-wrap items-end gap-3" onSubmit={(event) => { event.preventDefault(); void preview(); }}>
        <label>Saved recipe
          <select className="mt-1 block rounded border border-slate-700 bg-slate-950 p-2" value={recipeId} disabled={working}
            onChange={(event) => { setRecipeId(event.target.value); setReport(undefined); }}>
            <option value="">Choose a recipe</option>
            {recipes.map((recipe) => <option key={recipe.id} value={recipe.id}>{recipe.name} · v{recipe.version}</option>)}
          </select>
        </label>
        <label>Seed
          <input className="mt-1 block w-28 rounded border border-slate-700 bg-slate-950 p-2" inputMode="numeric" value={seed} disabled={working}
            onChange={(event) => { setSeed(event.target.value); setReport(undefined); }} />
        </label>
        <Button size="sm" variant="outline" type="submit" disabled={!recipeId || !valid || working}>{working ? 'Generating…' : 'Preview batch'}</Button>
      </form>
      {error && <p role="alert" className="text-rose-300">{error}</p>}
      {report && <>
        <p role="status">{report.overall_survival_rate === null ? 'No measurable labels in this sample.' : `${Math.round(report.overall_survival_rate * 100)}% of labels survived`} · Seed {report.seed}</p>
        <ul className="flex flex-wrap gap-3">{report.per_class.map((label) => (
          <li className="rounded border border-slate-700 px-2 py-1" key={label.class_id}>{label.name} · {label.surviving} / {label.original}</li>
        ))}</ul>
        <div className="grid gap-3 md:grid-cols-2">
          {report.samples.map((sample) => (
            <figure key={sample.media_id} className="space-y-2 rounded border border-slate-700 p-2">
              <figcaption>{sample.filename}{sample.error ? ` · ${sample.error}` : ` · ${sample.surviving_boxes} / ${sample.original_boxes} labels`}</figcaption>
              {!sample.error && <div className="grid grid-cols-2 gap-1">
                <img className="w-full" alt="Before augmentation" src={sample.before_url} />
                <img className="w-full" alt="After augmentation" src={sample.after_url} />
              </div>}
            </figure>
          ))}
        </div>
      </>}
    </section>
  );
}
