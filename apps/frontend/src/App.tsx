import { lazy, Suspense, useEffect, useState } from 'react';
import { Project } from '@vision-studio/shared-types';
import { Sidebar, navigationLabel, type NavItemKey } from './components/Sidebar';
import { Header } from './components/Header';
import { ProjectsView } from './views/ProjectsView';
import { LabelingStudioView } from './views/LabelingStudioView';
import { AugmentationStudioView } from './views/AugmentationStudioView';
import { TrainingConsoleView } from './views/TrainingConsoleView';
import { InferencePlaygroundView } from './views/InferencePlaygroundView';
import { MLOpsView } from './views/MLOpsView';
import { SettingsView } from './views/SettingsView';
import { QuickStartView } from './views/QuickStartView';
import { AppErrorBoundary } from './components/AppErrorBoundary';
import { readTrainingDevice } from './api/desktopSettings';

const GeoAiView = lazy(() => import('./views/GeoAiView').then((module) => ({ default: module.GeoAiView })));

export function App() {
  const [activeTab, setActiveTab] = useState<NavItemKey>('projects');
  const [selectedProject, setSelectedProject] = useState<Project | null>(null);
  const [labelingTarget, setLabelingTarget] = useState<{ mediaId: string; annotationId?: string }>();
  const [trainingDevice, setTrainingDevice] = useState('auto');

  useEffect(() => {
    let active = true;
    readTrainingDevice().then((value) => { if (active) setTrainingDevice(value); }).catch(() => {});
    return () => { active = false; };
  }, []);

  const handleSelectProject = (project: Project) => {
    setSelectedProject(project);
    setLabelingTarget(undefined);
    setActiveTab('labeling');
  };

  const openLabelingImage = (mediaId: string, annotationId?: string) => {
    setLabelingTarget({ mediaId, annotationId });
    setActiveTab('labeling');
  };
  const startGuide = (project: Project) => {
    setSelectedProject(project);
    setLabelingTarget(undefined);
    setActiveTab('quick-start');
  };

  const renderContent = () => {
    switch (activeTab) {
      case 'projects':
        return <ProjectsView onSelectProject={handleSelectProject} onStartGuide={startGuide} />;
      case 'quick-start':
        return <QuickStartView key={selectedProject?.id} project={selectedProject} onNavigate={setActiveTab} />;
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

      case 'training':
        return <TrainingConsoleView projectId={selectedProject?.id} defaultTrainingDevice={trainingDevice} onOpenDatasetImage={openLabelingImage} />;

      case 'inference':
        return <InferencePlaygroundView projectId={selectedProject?.id} />;
      case 'geoai':
        return (
          <Suspense fallback={<p className="workspace-page" role="status">Loading GeoAI map…</p>}>
            <GeoAiView project={selectedProject} onOpenProject={() => setActiveTab('projects')} />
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
        <Header title={navigationLabel(activeTab)} projectName={activeTab === 'projects' ? undefined : selectedProject?.name} />
        <main id="workspace-main" className="shell-main" tabIndex={-1}>
          <AppErrorBoundary key={`${activeTab}:${selectedProject?.id ?? ''}`}>{renderContent()}</AppErrorBoundary>
        </main>
      </div>
    </div>
  );
}

export default App;
