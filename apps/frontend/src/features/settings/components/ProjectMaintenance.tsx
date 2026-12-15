import { useState } from 'react';
import type { Project } from '@vision-studio/shared-types';
import { Button } from '@/shared/components/ui/button';
import { getProject, previewClassRetirement, renameProjectClass, retireProjectClass, updateProject, type ClassRetirementPlan } from '@/features/projects/api/projectsApi';

const field = 'mt-1 block w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-400';

interface Props {
  project: Project;
  onChange: (project: Project) => void;
}

export function ProjectMaintenance({ project, onChange }: Props) {
  const [projectName, setProjectName] = useState(project.name);
  const [description, setDescription] = useState(project.description ?? '');
  const [labelId, setLabelId] = useState(project.classes[0]?.id ?? '');
  const [labelName, setLabelName] = useState(project.classes[0]?.name ?? '');
  const [destination, setDestination] = useState('');
  const [plan, setPlan] = useState<ClassRetirementPlan | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');

  const perform = async (operation: () => Promise<void>) => {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await operation();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not update the project.');
    } finally {
      setBusy(false);
    }
  };

  const selectLabel = (id: string, current = project) => {
    setLabelId(id);
    setLabelName(current.classes.find((label) => label.id === id)?.name ?? '');
    setDestination('');
    setPlan(null);
  };

  return (
    <section aria-labelledby="project-maintenance-title" className="space-y-5 rounded-lg border border-slate-800 bg-slate-900 p-5">
      <h3 id="project-maintenance-title" className="font-semibold text-slate-100">Project maintenance</h3>
      <form className="space-y-3" onSubmit={(event) => {
        event.preventDefault();
        void perform(async () => {
          const updated = await updateProject(project.id, { name: projectName.trim(), description });
          onChange(updated);
          setProjectName(updated.name);
          setNotice('Project details saved.');
        });
      }}>
        <label className="block text-xs text-slate-300">Project name
          <input className={field} required maxLength={255} value={projectName} onChange={(event) => setProjectName(event.target.value)} disabled={busy} />
        </label>
        <label className="block text-xs text-slate-300">Project description
          <textarea className={field} rows={2} value={description} onChange={(event) => setDescription(event.target.value)} disabled={busy} />
        </label>
        <Button size="sm" variant="outline" type="submit" disabled={busy || !projectName.trim()}>Save project details</Button>
      </form>

      <fieldset disabled={busy} className="space-y-3 border-t border-slate-800 pt-4 text-xs text-slate-300">
        <legend className="pr-3 text-sm font-semibold text-slate-100">Labels</legend>
        <label className="block">Active label
          <select className={field} value={labelId} onChange={(event) => selectLabel(event.target.value)}>
            {project.classes.map((label) => <option key={label.id} value={label.id}>{label.name}</option>)}
          </select>
        </label>
        <form onSubmit={(event) => {
          event.preventDefault();
          setPlan(null);
          void perform(async () => {
            const updated = await renameProjectClass(project.id, labelId, labelName.trim());
            onChange({ ...project, classes: project.classes.map((label) => label.id === updated.id ? updated : label) });
            setLabelName(updated.name);
            setNotice('Label renamed. Its annotations kept their label ID.');
          });
        }} className="flex items-end gap-3">
          <label className="min-w-0 flex-1">New label name
            <input className={field} maxLength={100} required value={labelName} onChange={(event) => setLabelName(event.target.value)} />
          </label>
          <Button size="sm" variant="outline" type="submit" disabled={!labelId || !labelName.trim()}>Rename label</Button>
        </form>
        <form onSubmit={(event) => {
          event.preventDefault();
          setPlan(null);
          void perform(async () => setPlan(await previewClassRetirement(project.id, labelId, destination || null)));
        }} className="space-y-2">
          <label className="block">Replacement label
            <select className={field} value={destination} onChange={(event) => { setDestination(event.target.value); setPlan(null); }}>
              <option value="">Retire an unused label</option>
              {project.classes.filter((label) => label.id !== labelId).map((label) =>
                <option key={label.id} value={label.id}>{label.name}</option>
              )}
            </select>
          </label>
          <Button size="sm" variant="outline" type="submit" disabled={!labelId || project.classes.length < 2}>Preview impact</Button>
        </form>
        {plan && (
          <div className="space-y-2 rounded border border-amber-500/40 bg-amber-950/30 p-3" aria-label="Label change preview">
            <p>{plan.destination_name
              ? `Move ${plan.annotation_count} annotations across ${plan.image_count} images from ${plan.source_name} to ${plan.destination_name}.`
              : `Retire ${plan.source_name}. It has no annotations.`}
            </p>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" type="button" onClick={() => {
                const confirmed = plan;
                setPlan(null);
                void perform(async () => {
                  const applied = await retireProjectClass(project.id, confirmed);
                  const current = await getProject(project.id);
                  onChange(current);
                  selectLabel(applied.destination_id ?? current.classes[0]?.id ?? '', current);
                  setNotice(applied.destination_id ? 'Labels merged.' : 'Label retired.');
                });
              }}>{plan.destination_id ? 'Confirm merge' : 'Confirm retirement'}</Button>
              <Button size="sm" type="button" variant="ghost" onClick={() => setPlan(null)}>Cancel preview</Button>
            </div>
          </div>
        )}
      </fieldset>
      {notice && <p role="status" className="text-xs text-emerald-300">{notice}</p>}
      {error && <p role="alert" className="text-xs text-rose-300">{error}</p>}
    </section>
  );
}
