import React, { useState, useEffect } from 'react';
import { Project, ProjectCreate } from '@vision-studio/shared-types';
import { fetchProjects, createProject, deleteProject } from '@/features/projects/api/projectsApi';
import { ProjectGrid } from '@/features/projects/components/ProjectGrid';
import { CreateProjectWizard } from '@/features/projects/components/CreateProjectWizard';
import { DeleteProjectModal } from '@/features/projects/components/DeleteProjectModal';
import { Button } from '@/shared/components/ui/button';
import { WorkspaceHeading } from '@/shared/components/WorkspaceHeading';
import { ImageryDomains } from '@/shared/components/ImageryDomains';
import { ArrowUpRight, FolderInput, Plus, RefreshCw, ScanLine, Tags } from 'lucide-react';

interface ProjectsViewProps {
  onSelectProject?: (project: Project) => void;
  onStartGuide?: (project: Project) => void;
}

export const ProjectsView: React.FC<ProjectsViewProps> = ({ onSelectProject, onStartGuide }) => {
  const [projects, setProjects] = useState<Project[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [wizard, setWizard] = useState<'create' | 'guided' | null>(null);
  const [deletingProject, setDeletingProject] = useState<Project | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadProjects = async () => {
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const data = await fetchProjects();
      setProjects(data);
    } catch (cause) {
      setErrorMsg(cause instanceof Error ? cause.message : 'Could not load projects.');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadProjects();
  }, []);

  const handleCreateProject = async (data: ProjectCreate) => {
    const newProj = await createProject(data);
    setProjects((previous) => [newProj, ...previous]);
    if (wizard === 'guided') onStartGuide?.(newProj);
  };

  const handleDeleteConfirm = async (projectId: string) => {
    await deleteProject(projectId);
    setProjects((previous) => previous.filter((project) => project.id !== projectId));
  };

  return (
    <div className="workspace-page">
      <WorkspaceHeading title="Projects" description="Manage your image datasets, labels, and model runs." actions={
        <>
          <Button variant="outline" onClick={loadProjects} disabled={isLoading}>
            <RefreshCw size={15} aria-hidden="true" /> Refresh
          </Button>
          <Button data-testid="btn-create-project-open" onClick={() => setWizard('create')}>
            <Plus size={17} aria-hidden="true" /> Create Project
          </Button>
          {!!projects.length && onStartGuide && (
            <Button variant="outline" onClick={() => setWizard('guided')}>
              Start guided setup <ArrowUpRight size={15} aria-hidden="true" />
            </Button>
          )}
        </>
      } />

      {errorMsg && (
        <div role="alert" className="bg-rose-500/10 border border-rose-500/30 text-rose-300 text-sm p-4 rounded-lg">
          {errorMsg}
        </div>
      )}

      {isLoading ? (
        <p role="status" className="py-12 text-slate-400 text-sm">Loading projects…</p>
      ) : projects.length === 0 && !errorMsg && onStartGuide ? (
        <>
          <section aria-labelledby="first-project-title" className="library-intro">
            <div className="library-intro-copy">
              <h2 id="first-project-title">Create your first imagery project</h2>
              <p>Import images, label objects, and train a model. Review its predictions on a real image.</p>
              <Button variant="outline" size="lg" onClick={() => setWizard('guided')}>
                Start guided setup <ArrowUpRight size={16} aria-hidden="true" />
              </Button>
            </div>
            <ImageryDomains />
          </section>
          <ol className="library-workflow" aria-label="Guided setup stages">
            <li><FolderInput size={18} aria-hidden="true" /><div><h3>Import images</h3><p>Bring in individual images, a folder, or a ZIP archive.</p></div></li>
            <li><Tags size={18} aria-hidden="true" /><div><h3>Label objects</h3><p>Draw boxes and polygons with the keyboard or pointer.</p></div></li>
            <li><ScanLine size={18} aria-hidden="true" /><div><h3>Train and review</h3><p>Capture a dataset version, then run predictions against it.</p></div></li>
          </ol>
        </>
      ) : !errorMsg && (
        <ProjectGrid
          projects={projects}
          onOpenProject={(proj) => onSelectProject?.(proj)}
          onDeleteProject={(proj) => setDeletingProject(proj)}
          onOpenCreateWizard={() => setWizard('create')}
        />
      )}

      <CreateProjectWizard
        isOpen={wizard !== null}
        guided={wizard === 'guided'}
        onClose={() => setWizard(null)}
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
