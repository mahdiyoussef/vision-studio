import { useState } from 'react';
import type { Project } from '@vision-studio/shared-types';
import { Search } from 'lucide-react';
import { ProjectCard } from './ProjectCard';
import { Button } from '@/shared/components/ui/button';

interface ProjectGridProps {
  projects: Project[];
  onOpenProject: (project: Project) => void;
  onDeleteProject: (project: Project) => void;
  onOpenCreateWizard: () => void;
}

export function ProjectGrid({ projects, onOpenProject, onDeleteProject, onOpenCreateWizard }: ProjectGridProps) {
  const [query, setQuery] = useState('');
  if (!projects.length) {
    return (
      <section className="panel space-y-3">
        <h2 className="panel-title">No projects yet</h2>
        <p className="text-sm text-slate-400">Create a project to import images and define labels.</p>
        <Button onClick={onOpenCreateWizard}>Create Project</Button>
      </section>
    );
  }

  const search = query.trim().toLowerCase();
  const visibleProjects = projects.filter((project) => [project.name, project.description, project.task_type].some((value) => value?.toLowerCase().includes(search)));

  return (
    <section aria-labelledby="project-list-heading">
      <div className="project-list-heading">
        <div>
          <h2 id="project-list-heading">Project library</h2>
          <p>{projects.length} {projects.length === 1 ? 'project' : 'projects'}</p>
        </div>
        <label className="project-library-search">
          <Search size={16} aria-hidden="true" />
          <span className="sr-only">Search projects</span>
          <input type="search" placeholder="Search projects" value={query} onChange={(event) => setQuery(event.target.value)} />
        </label>
      </div>
      <ul className="project-list">
        {visibleProjects.map((project) => (
          <ProjectCard key={project.id} project={project} onOpen={onOpenProject} onDelete={onDeleteProject} />
        ))}
      </ul>
      {visibleProjects.length === 0 && <p className="panel text-sm text-muted-foreground" role="status">No projects match your search.</p>}
    </section>
  );
}
