import { useEffect, useState } from 'react';
import type { Project } from '@vision-studio/shared-types';
import { fetchProjectMedia } from '@/api/mediaApi';
import { fetchTrainingRuns } from '@/api/trainingApi';
import { Button } from '@/components/ui/button';
import { WorkspaceHeading } from '@/components/WorkspaceHeading';
import { ArrowUpRight, FlaskConical, ImagePlus, ScanLine, Tags } from 'lucide-react';
import type { NavItemKey } from '@/components/Sidebar';

interface Progress {
  images: number;
  labeled: number;
  realModels: number;
  demoRuns: number;
}

export function QuickStartView({ project, onNavigate }: {
  project: Project | null;
  onNavigate: (tab: NavItemKey) => void;
}) {
  const [progress, setProgress] = useState<Progress>();
  const [progressMessage, setProgressMessage] = useState('');
  const projectId = project?.id;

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
      });
      setProgressMessage('');
    }).catch(() => {
      if (active) setProgressMessage('Project progress is temporarily unavailable.');
    });
    return () => { active = false; };
  }, [projectId]);

  if (!project) {
    return (
      <section className="workspace-page" aria-label="Quick start">
        <WorkspaceHeading title="From images to predictions" description="Create or open a project to import images, label objects, train a model, and inspect predictions." />
        <Button onClick={() => onNavigate('projects')}>Open Projects <ArrowUpRight size={16} aria-hidden="true" /></Button>
      </section>
    );
  }

  const steps: { title: string; description: string; status?: string; action: string; tab: NavItemKey; Icon: typeof ImagePlus }[] = [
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
      description: 'Choose an image, open Keyboard labeling, and draw a box around each object. Save and next commits your labels.',
      status: progress ? `${progress.labeled} ${progress.labeled === 1 ? 'image' : 'images'} with saved labels` : undefined,
      action: 'Open labeling tools',
      tab: 'labeling',
      Icon: Tags,
    },
    {
      title: 'Train a detector',
      description: 'Use at least two distinct image groups and label examples in both splits. Use demo mode to practice the job controls, or configure the Python runtime for real training.',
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

  return (
    <section className="workspace-page" aria-label="Quick start">
      <WorkspaceHeading title="From images to predictions" description={project.name} />
      {progressMessage && <p role="status" className="text-xs text-slate-400">{progressMessage}</p>}
      <ol className="guide-steps" aria-label="Project workflow">
        {steps.map(({ title, description, status, action, tab, Icon }) => (
          <li key={title}>
            <span className="guide-step-icon"><Icon size={18} aria-hidden="true" /></span>
            <div className="guide-step-copy">
              <h2>{title}</h2>
              <p>{description}</p>
              {status && <p className="guide-step-status">{status}</p>}
            </div>
            <Button size="sm" variant="outline" onClick={() => onNavigate(tab)}>{action} <ArrowUpRight size={14} aria-hidden="true" /></Button>
          </li>
        ))}
      </ol>
    </section>
  );
}
