import type { Project } from '@vision-studio/shared-types';
import { ArrowUpRight, Folder, Trash2 } from 'lucide-react';
import { Button } from '@/shared/components/ui/button';

interface ProjectCardProps {
  project: Project;
  onOpen: (project: Project) => void;
  onDelete: (project: Project) => void;
}

export function ProjectCard({ project, onOpen, onDelete }: ProjectCardProps) {
  const formattedDate = new Date(project.created_at).toLocaleDateString(undefined, {
    month: 'short', day: 'numeric', year: 'numeric',
  });

  return (
    <li className="project-record" data-testid={`project-card-${project.id}`}>
      <div className="project-record-name">
        <span className="project-record-icon"><Folder size={18} aria-hidden="true" /></span>
        <div className="min-w-0">
          <h3>{project.name}</h3>
          {project.description && <p className="line-clamp-2">{project.description}</p>}
        </div>
      </div>
      <div className="project-record-task">
        <p className="capitalize">{project.task_type}</p>
        {project.classes.length > 0 && (
          <ul className="project-class-list" aria-label="Label classes">
            {project.classes.slice(0, 4).map((label) => (
              <li key={label.id}><span style={{ backgroundColor: label.color }} aria-hidden="true" />{label.name}</li>
            ))}
            {project.classes.length > 4 && <li>+{project.classes.length - 4} more</li>}
          </ul>
        )}
      </div>
      <div className="project-record-meta">
        <p>{project.media_count || 0} images</p>
        <time dateTime={project.created_at}>{formattedDate}</time>
      </div>
      <div className="project-record-actions">
        <Button type="button" variant="outline" size="sm" onClick={() => onOpen(project)}>
          Open Workspace <ArrowUpRight size={14} aria-hidden="true" />
        </Button>
        <Button type="button" variant="ghost" size="icon" aria-label={`Delete ${project.name}`}
          title={`Delete ${project.name}`} data-testid={`btn-delete-project-${project.id}`} onClick={() => onDelete(project)}>
          <Trash2 size={16} aria-hidden="true" />
        </Button>
      </div>
    </li>
  );
}
