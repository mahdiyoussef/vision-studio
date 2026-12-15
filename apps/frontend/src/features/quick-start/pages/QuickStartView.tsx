import { useEffect, useState } from 'react';
import type { Project } from '@vision-studio/shared-types';
import { applyImportBatch, previewImport } from '@/features/media/api/datasetImportApi';
import { fetchGeoReferences, saveGeoReference } from '@/features/geoai/api/geoApi';
import { fetchProjectMedia } from '@/features/media/api/mediaApi';
import { fetchProjects } from '@/features/projects/api/projectsApi';
import { fetchHealth, type HealthResponse } from '@/services/studioApi';
import { fetchTrainingRuns } from '@/features/training/api/trainingApi';
import { Button } from '@/shared/components/ui/button';
import { WorkspaceHeading } from '@/shared/components/WorkspaceHeading';
import { ArrowUpRight, FlaskConical, ImagePlus, ListChecks, Map, ScanLine, Tags } from 'lucide-react';
import type { NavItemKey } from '@/shared/components/Sidebar';
import { projectRecipes } from '@/shared/lib/projectRecipes';

interface Progress {
  images: number;
  labeled: number;
  realModels: number;
  demoRuns: number;
  pixelBytes: number;
}

export function QuickStartView({ project, onNavigate, onResume }: {
  project: Project | null;
  onNavigate: (tab: NavItemKey) => void;
  onResume?: (project: Project) => void;
}) {
  const [progress, setProgress] = useState<Progress>();
  const [progressMessage, setProgressMessage] = useState('');
  const [savedProjects, setSavedProjects] = useState<Project[]>([]);
  const [savedProjectId, setSavedProjectId] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState<'sample' | 'health'>();
  const [feedback, setFeedback] = useState('');
  const [actionError, setActionError] = useState('');
  const [health, setHealth] = useState<HealthResponse>();
  const projectId = project?.id;
  const recipe = project?.recipe_id ? projectRecipes[project.recipe_id] : undefined;

  useEffect(() => {
    if (projectId || !onResume) return;
    let active = true;
    fetchProjects().then((projects) => {
      if (active) setSavedProjects(projects.filter((item) => item.recipe_id));
    }).catch(() => { if (active) setActionError('Could not load saved recipes. Open Projects to retry.'); });
    return () => { active = false; };
  }, [projectId, onResume]);

  useEffect(() => {
    if (!projectId) return;
    let active = true;
    setProgress(undefined);
    setProgressMessage('Loading project progress…');
    Promise.all([fetchProjectMedia(projectId), fetchTrainingRuns(projectId)]).then(([media, runs]) => {
      if (!active) return;
      setProgress({
        images: media.length,
        labeled: media.filter((image) => (image.annotations_count ?? 0) > 0).length,
        realModels: runs.filter((run) => run.status === 'completed' && run.execution_mode === 'real').length,
        demoRuns: runs.filter((run) => run.status === 'completed' && run.execution_mode === 'demo').length,
        pixelBytes: media.reduce((sum, image) => sum + (image.width ?? 0) * (image.height ?? 0) * 3, 0),
      });
      setProgressMessage('');
    }).catch(() => {
      if (active) setProgressMessage('Project progress is temporarily unavailable.');
    });
    return () => { active = false; };
  }, [projectId, refresh]);

  async function addSample() {
    if (!recipe || !projectId || busy) return;
    setBusy('sample');
    setFeedback('');
    setActionError('');
    setHealth(undefined);
    try {
      const response = await fetch(recipe.sample);
      if (!response.ok) throw new Error('The bundled practice image could not load.');
      const bytes = await response.blob();
      const file = new File([bytes], recipe.sampleName, { type: bytes.type });
      let session = await previewImport(projectId, [file], { source: `Vision Studio ${recipe.title} practice image` });
      if (session.remaining) session = await applyImportBatch(projectId, session.id);
      const item = session.entries.find((row) => row.status === 'imported' || row.status === 'duplicate');
      if (!item?.media_id) throw new Error(session.entries[0]?.reason ?? 'The practice image could not be added.');
      if (recipe.bounds) {
        const references = await fetchGeoReferences(projectId);
        if (!references.some((reference) => reference.media_id === item.media_id)) {
          await saveGeoReference(projectId, item.media_id, recipe.bounds);
        }
      }
      setFeedback(item.status === 'imported' ? 'Practice image added.' : 'The practice image is already in this project.');
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : 'The practice image could not be added.');
    } finally {
      setRefresh((count) => count + 1);
      setBusy(undefined);
    }
  }

  async function checkDataset() {
    if (!projectId || busy) return;
    setBusy('health');
    setFeedback('');
    setActionError('');
    setHealth(undefined);
    try {
      setHealth(await fetchHealth(projectId));
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : 'The dataset check could not run.');
    } finally {
      setBusy(undefined);
    }
  }

  if (!project) {
    return (
      <section className="workspace-page" aria-label="Quick start">
        <WorkspaceHeading title="From images to predictions" description="Create or open a project to import images, label objects, train a model, and inspect predictions." />
        <Button onClick={() => onNavigate('projects')}>Open Projects <ArrowUpRight size={16} aria-hidden="true" /></Button>
        {savedProjects.length > 0 && (
          <form className="panel recipe-resume" onSubmit={(event) => {
            event.preventDefault();
            const selected = savedProjects.find(({ id }) => id === savedProjectId);
            if (selected) onResume?.(selected);
          }}>
            <label htmlFor="resume-recipe">Saved recipe project</label>
            <select id="resume-recipe" className="recipe-select" value={savedProjectId} required onChange={(event) => setSavedProjectId(event.target.value)}>
              <option value="">Choose a project</option>
              {savedProjects.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
            <Button type="submit" disabled={!savedProjectId}>Resume guide</Button>
          </form>
        )}
        {actionError && <p role="alert" className="text-sm text-rose-300 mt-4">{actionError}</p>}
      </section>
    );
  }

  const steps: { title: string; description: string; status?: string; action: string; tab?: NavItemKey; Icon: typeof ImagePlus }[] = [
    {
      title: 'Import images',
      description: 'Add images with Upload images or use Import folder or ZIP to review a larger import.',
      status: progress ? `${progress.images} imported` : undefined,
      action: 'Open image import',
      tab: 'labeling',
      Icon: ImagePlus,
    },
    {
      title: 'Label objects',
      description: recipe ? `${recipe.guidance} Use Save and next to commit your labels.`
        : 'Choose an image, open Keyboard labeling, and draw a box around each object. Save and next commits your labels.',
      status: progress ? `${progress.labeled} ${progress.labeled === 1 ? 'image' : 'images'} with saved labels` : undefined,
      action: 'Open labeling tools',
      tab: 'labeling',
      Icon: Tags,
    },
    {
      title: 'Validate the dataset',
      description: 'Check for empty classes, imbalanced labels, and near-duplicate images before creating a dataset version.',
      status: health ? `${health.flags.length} dataset findings · ${health.image_count} images checked` : undefined,
      action: busy === 'health' ? 'Checking dataset…' : 'Check dataset',
      Icon: ListChecks,
    },
    {
      title: project.task_type === 'segmentation' ? 'Practice a training run' : 'Train a detector',
      description: project.task_type === 'segmentation'
        ? 'Review the saved masks in Labeling and use demo mode to practice the job controls. Real mask training requires the task-specific training adapter.'
        : 'Use at least two distinct image groups and label examples in both splits. Use demo mode to practice the job controls, or configure the Python runtime for real training.',
      status: progress ? `Completed runs · ${progress.realModels} real · ${progress.demoRuns} demo` : undefined,
      action: 'Open training',
      tab: 'training',
      Icon: FlaskConical,
    },
    {
      title: 'Inspect predictions',
      description: 'Choose a stored image and run a trained model. Demo predictions let you practice inspecting the overlay.',
      action: 'Open inference',
      tab: 'inference',
      Icon: ScanLine,
    },
  ];
  if (recipe?.bounds) steps.push({
    title: 'Check the map overlay',
    description: 'Inspect the practice footprint and export the mapped labels as GeoJSON.',
    action: 'Open GeoAI map', tab: 'geoai', Icon: Map,
  });

  return (
    <section className="workspace-page" aria-label="Quick start">
      <WorkspaceHeading title={recipe?.title ?? 'From images to predictions'} description={project.name} />
      {recipe && (
        <div className="panel recipe-sample">
          <img src={recipe.sample} alt="" width={192} height={128} />
          <div>
            <h2 className="panel-title">Practice image</h2>
            <p>{recipe.bounds ? 'Synthetic aerial scene with a practice map extent.' : recipe.description}</p>
            <p>{progress?.pixelBytes
              ? `Current images occupy about ${(progress.pixelBytes / 1048576).toFixed(1)} MiB as decoded RGB pixels.`
              : 'Start with one practice image. Add at least two separate capture groups for training and validation.'}</p>
            <Button size="sm" variant="outline" disabled={!!busy} onClick={() => void addSample()}>
              {busy === 'sample' ? 'Adding practice image…' : 'Add practice image'}
            </Button>
          </div>
        </div>
      )}
      {progressMessage && <p role="status" className="text-xs text-slate-400">{progressMessage}</p>}
      {feedback && <p role="status" className="text-sm text-slate-300">{feedback}</p>}
      {actionError && <p role="alert" className="text-sm text-rose-300">{actionError}</p>}
      <ol className="guide-steps" aria-label="Project workflow">
        {steps.map(({ title, description, status, action, tab, Icon }) => (
          <li key={title}>
            <span className="guide-step-icon"><Icon size={18} aria-hidden="true" /></span>
            <div className="guide-step-copy">
              <h2>{title}</h2>
              <p>{description}</p>
              {status && <p className="guide-step-status">{status}</p>}
              {!tab && health && health.flags.length > 0 && (
                <ul className="text-xs text-slate-300 grid gap-1" aria-label="Dataset findings">
                  {health.flags.map((finding, index) => <li key={index}>{finding.message}</li>)}
                </ul>
              )}
              {!tab && <Button variant="ghost" size="sm" onClick={() => onNavigate('dataset-doctor')}>Open dataset doctor</Button>}
            </div>
            <Button size="sm" variant="outline" disabled={!tab && !!busy}
              onClick={() => tab ? onNavigate(tab) : void checkDataset()}>{action} {tab && <ArrowUpRight size={14} aria-hidden="true" />}</Button>
          </li>
        ))}
      </ol>
    </section>
  );
}
