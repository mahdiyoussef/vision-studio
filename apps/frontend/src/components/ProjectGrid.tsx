import type { Project } from '@vision-studio/shared-types';
import { ProjectCard } from './ProjectCard';
import { Button } from './ui/button';

interface ProjectGridProps {
  projects: Project[];
  onOpenProject: (project: Project) => void;
  onDeleteProject: (project: Project) => void;
  onOpenCreateWizard: () => void;
}

export function ProjectGrid({ projects, onOpenProject, onDeleteProject, onOpenCreateWizard }: ProjectGridProps) {
  if (!projects.length) {
    return (
      <section className="panel space-y-3">
        <h2 className="panel-title">No projects yet</h2>
        <p className="text-sm text-slate-400">Create a project to import images and define labels.</p>
        <Button onClick={onOpenCreateWizard}>Create Project</Button>
      </section>
    );
  }

  return (
    <section aria-labelledby="project-list-heading">
      <div className="project-list-heading">
        <h2 id="project-list-heading">Project library</h2>
        <span>{projects.length} {projects.length === 1 ? 'project' : 'projects'}</span>
      </div>
      <ul className="project-list">
        {projects.map((project) => (
          <ProjectCard key={project.id} project={project} onOpen={onOpenProject} onDelete={onDeleteProject} />
        ))}
      </ul>
    </section>
  );
}
