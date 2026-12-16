import { lazy, Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Project } from '@vision-studio/shared-types';
import { Sidebar, navigationLabel, type NavItemKey } from '@/shared/components/Sidebar';
import { Header } from '@/shared/components/Header';
import { WorkspaceCommands } from '@/shared/components/WorkspaceCommands';
import { ProjectsView } from '@/features/projects/pages/ProjectsView';
import { LabelingStudioView } from '@/features/labeling/pages/LabelingStudioView';
import { AugmentationStudioView } from '@/features/augmentation/pages/AugmentationStudioView';
import { TrainingConsoleView } from '@/features/training/pages/TrainingConsoleView';
import { InferencePlaygroundView } from '@/features/inference/pages/InferencePlaygroundView';
import { MLOpsView } from '@/features/mlops/pages/MLOpsView';
import { SettingsView } from '@/features/settings/pages/SettingsView';
import { QuickStartView } from '@/features/quick-start/pages/QuickStartView';
import { DatasetDoctorView } from '@/features/datasets/pages/DatasetDoctorView';
import { AppErrorBoundary } from '@/shared/components/AppErrorBoundary';
import { readTrainingDevice } from '@/services/runtimeSettings';

const GeoAiView = lazy(() => import('@/features/geoai/pages/GeoAiView').then((module) => ({ default: module.GeoAiView })));

export function App() {
  const [activeTab, setActiveTab] = useState<NavItemKey>('projects');
  const [selectedProject, setSelectedProject] = useState<Project | null>(null);
  const [labelingTarget, setLabelingTarget] = useState<{ mediaId: string; annotationId?: string }>();
  const [trainingDevice, setTrainingDevice] = useState('auto');
  const [commandsOpen, setCommandsOpen] = useState(false);
  const main = useRef<HTMLElement>(null);

  useLayoutEffect(() => {
    main.current?.scrollTo?.(0, 0);
  }, [activeTab]);

  useEffect(() => {
    let active = true;
    readTrainingDevice().then((value) => { if (active) setTrainingDevice(value); }).catch(() => {});
    return () => { active = false; };
  }, []);

  useEffect(() => {
    function openWorkspaceCommands(event: KeyboardEvent) {
      if (event.defaultPrevented || event.repeat || event.isComposing || commandsOpen ||
          event.altKey || !(event.ctrlKey || event.metaKey) || !event.shiftKey || event.key.toLowerCase() !== 'k' ||
          document.querySelector('[role="dialog"][data-state="open"]')) return;
      event.preventDefault();
      setCommandsOpen(true);
    }
    document.addEventListener('keydown', openWorkspaceCommands);
    return () => document.removeEventListener('keydown', openWorkspaceCommands);
  }, [commandsOpen]);

  const handleSelectProject = (project: Project) => {
    setSelectedProject(project);
    setLabelingTarget(undefined);
    setActiveTab('labeling');
  };

  const openLabelingImage = (mediaId: string, annotationId?: string) => {
    setLabelingTarget({ mediaId, annotationId });
    setActiveTab('labeling');
  };
  const startGuide = useCallback((project: Project) => {
    setSelectedProject(project);
    setLabelingTarget(undefined);
    setActiveTab('quick-start');
  }, []);

  const renderContent = () => {
    switch (activeTab) {
      case 'projects':
        return <ProjectsView onSelectProject={handleSelectProject} onStartGuide={startGuide} />;
      case 'quick-start':
        return <QuickStartView key={selectedProject?.id} project={selectedProject} onNavigate={setActiveTab} onResume={startGuide} />;
      case 'labeling':
        if (selectedProject) {
          return (
            <LabelingStudioView
              project={selectedProject}
              onProjectChange={setSelectedProject}
              initialMediaId={labelingTarget?.mediaId}
              initialAnnotationId={labelingTarget?.annotationId}
              onBackToDashboard={() => setActiveTab('projects')}
            />
          );
        }
        return <ProjectsView onSelectProject={handleSelectProject} onStartGuide={startGuide} />;
      case 'augmentation':
        return <AugmentationStudioView projectId={selectedProject?.id} />;
      case 'dataset-doctor':
        return <DatasetDoctorView key={selectedProject?.id} projectId={selectedProject?.id}
          onOpenProjects={() => setActiveTab('projects')} onOpenImage={openLabelingImage} />;

      case 'training':
        return <TrainingConsoleView projectId={selectedProject?.id} defaultTrainingDevice={trainingDevice} onOpenDatasetImage={openLabelingImage} />;

      case 'inference':
        return <InferencePlaygroundView projectId={selectedProject?.id} />;
      case 'geoai':
        return (
          <Suspense fallback={<p className="workspace-page" role="status">Loading GeoAI map…</p>}>
            <GeoAiView
              project={selectedProject}
              onOpenProject={() => setActiveTab('projects')}
              onOpenFeature={openLabelingImage}
            />
          </Suspense>
        );
      case 'mlops':
        return <MLOpsView key={selectedProject?.id} projectId={selectedProject?.id} onOpenImage={openLabelingImage} />;
      case 'settings':
        return <SettingsView project={selectedProject} onProjectChange={setSelectedProject} onTrainingDeviceChange={setTrainingDevice} onOpenImage={openLabelingImage} />;
      default:
        return <ProjectsView onSelectProject={handleSelectProject} onStartGuide={startGuide} />;
    }
  };

  return (
    <div className="app-shell">
      <a href="#workspace-main" className="skip-link">Skip to workspace</a>
      <Sidebar activeTab={activeTab} onSelectTab={setActiveTab} />
      <div className="shell-content">
        <Header title={navigationLabel(activeTab)} projectName={activeTab === 'projects' ? undefined : selectedProject?.name}
          onOpenCommands={() => setCommandsOpen(true)} />
        <main id="workspace-main" className="shell-main" tabIndex={-1} ref={main}>
          <AppErrorBoundary key={`${activeTab}:${selectedProject?.id ?? ''}`}>{renderContent()}</AppErrorBoundary>
        </main>
      </div>
      {commandsOpen && <WorkspaceCommands onClose={() => setCommandsOpen(false)} onNavigate={(tab) => {
        setActiveTab(tab);
        setCommandsOpen(false);
        requestAnimationFrame(() => document.getElementById('workspace-main')?.focus());
      }} />}
    </div>
  );
}

export default App;
