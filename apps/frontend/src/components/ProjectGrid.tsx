import React from 'react';
import { Project } from '@vision-studio/shared-types';
import { ProjectCard } from './ProjectCard';
import { FolderKanban } from 'lucide-react';

interface ProjectGridProps {
  projects: Project[];
  onOpenProject: (project: Project) => void;
  onDeleteProject: (project: Project) => void;
  onOpenCreateWizard: () => void;
}

export const ProjectGrid: React.FC<ProjectGridProps> = ({
  projects,
  onOpenProject,
  onDeleteProject,
  onOpenCreateWizard,
}) => {
  if (projects.length === 0) {
    return (
      <div className="glass-panel p-12 text-center flex flex-col items-center gap-3 border-dashed border-slate-800">
        <FolderKanban className="h-12 w-12 text-slate-600" />
        <h3 className="text-base font-semibold text-slate-200">No Projects Found</h3>
        <p className="text-xs text-slate-400 max-w-md">
          Get started by creating your first computer vision project. Define task type and class labels to begin labeling and training models.
        </p>
        <button
          onClick={onOpenCreateWizard}
          className="mt-2 text-xs px-4 py-2 bg-blue-600 hover:bg-blue-500 text-white font-medium rounded-md transition-colors"
        >
          Create Project
        </button>
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
      {projects.map((project) => (
        <ProjectCard
          key={project.id}
          project={project}
          onOpen={onOpenProject}
          onDelete={onDeleteProject}
        />
      ))}
    </div>
  );
};
