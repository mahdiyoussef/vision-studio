import React, { useState, useEffect } from 'react';
import { Project, ProjectCreate } from '@vision-studio/shared-types';
import { fetchProjects, createProject, deleteProject } from '@/api/projectsApi';
import { ProjectGrid } from '@/components/ProjectGrid';
import { CreateProjectWizard } from '@/components/CreateProjectWizard';
import { DeleteProjectModal } from '@/components/DeleteProjectModal';
import { Button } from '@/components/ui/button';
import { Plus, RefreshCw, FolderKanban } from 'lucide-react';

interface ProjectsViewProps {
  onSelectProject?: (project: Project) => void;
}

export const ProjectsView: React.FC<ProjectsViewProps> = ({ onSelectProject }) => {
  const [projects, setProjects] = useState<Project[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isWizardOpen, setIsWizardOpen] = useState(false);
  const [deletingProject, setDeletingProject] = useState<Project | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadProjects = async () => {
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const data = await fetchProjects();
      setProjects(data);
    } catch (err: any) {
      setErrorMsg('Failed to load projects from backend API.');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadProjects();
  }, []);

  const handleCreateProject = async (data: ProjectCreate) => {
    const newProj = await createProject(data);
    setProjects([newProj, ...projects]);
  };

  const handleDeleteConfirm = async (projectId: string) => {
    await deleteProject(projectId);
    setProjects(projects.filter((p) => p.id !== projectId));
  };

  return (
    <div className="p-6 space-y-6 max-w-7xl mx-auto">
      <div className="flex justify-between items-center">
        <div>
          <h2 className="text-xl font-bold text-slate-100 flex items-center gap-2">
            <FolderKanban className="h-5 w-5 text-blue-400" /> Projects Dashboard
          </h2>
          <p className="text-xs text-slate-400 mt-1">
            Manage computer vision datasets, define class schemas, and launch training runs.
          </p>
        </div>

        <div className="flex gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={loadProjects}
            className="border-slate-800 bg-slate-900/60 hover:bg-slate-800 text-slate-300"
          >
            <RefreshCw className={`h-4 w-4 mr-1.5 ${isLoading ? 'animate-spin' : ''}`} /> Refresh
          </Button>

          <Button
            data-testid="btn-create-project-open"
            size="sm"
            onClick={() => setIsWizardOpen(true)}
            className="bg-blue-600 hover:bg-blue-500 text-white font-medium shadow-sm shadow-blue-500/20"
          >
            <Plus className="h-4 w-4 mr-1.5" /> Create Project
          </Button>
        </div>
      </div>

      {errorMsg && (
        <div className="bg-rose-500/10 border border-rose-500/30 text-rose-400 text-xs p-3 rounded-md">
          {errorMsg}
        </div>
      )}

      {isLoading ? (
        <div className="flex justify-center items-center py-20 text-slate-500 text-xs">
          <RefreshCw className="h-5 w-5 animate-spin mr-2" /> Loading projects...
        </div>
      ) : (
        <ProjectGrid
          projects={projects}
          onOpenProject={(proj) => onSelectProject?.(proj)}
          onDeleteProject={(proj) => setDeletingProject(proj)}
          onOpenCreateWizard={() => setIsWizardOpen(true)}
        />
      )}

      <CreateProjectWizard
        isOpen={isWizardOpen}
        onClose={() => setIsWizardOpen(false)}
        onSubmit={handleCreateProject}
      />

      <DeleteProjectModal
        project={deletingProject}
        isOpen={deletingProject !== null}
        onClose={() => setDeletingProject(null)}
        onConfirm={handleDeleteConfirm}
      />
    </div>
  );
};
