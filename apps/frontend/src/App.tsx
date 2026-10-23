import { useState } from 'react';
import { Project } from '@vision-studio/shared-types';
import { Sidebar, NavItemKey } from './components/Sidebar';
import { Header } from './components/Header';
import { ProjectsView } from './views/ProjectsView';
import { LabelingStudioView } from './views/LabelingStudioView';
import { AugmentationStudioView } from './views/AugmentationStudioView';
import { TrainingConsoleView } from './views/TrainingConsoleView';
import { InferencePlaygroundView } from './views/InferencePlaygroundView';
import { MLOpsView } from './views/MLOpsView';
import { GenericModuleView } from './views/GenericModuleView';
import { Settings } from 'lucide-react';

export function App() {
  const [activeTab, setActiveTab] = useState<NavItemKey>('projects');
  const [selectedProject, setSelectedProject] = useState<Project | null>(null);

  const handleSelectProject = (project: Project) => {
    setSelectedProject(project);
    setActiveTab('labeling');
  };

  const renderContent = () => {
    switch (activeTab) {
      case 'projects':
        return <ProjectsView onSelectProject={handleSelectProject} />;
      case 'labeling':
        if (selectedProject) {
          return (
            <LabelingStudioView
              project={selectedProject}
              onBackToDashboard={() => setActiveTab('projects')}
            />
          );
        }
        return <ProjectsView onSelectProject={handleSelectProject} />;
      case 'augmentation':
        return <AugmentationStudioView projectId={selectedProject?.id} />;

      case 'training':
        return <TrainingConsoleView projectId={selectedProject?.id} />;

      case 'inference':
        return <InferencePlaygroundView projectId={selectedProject?.id} />;
      case 'mlops':
        return <MLOpsView projectId={selectedProject?.id} />;
      case 'settings':
        return (
          <GenericModuleView
            title="Application Settings"
            description="Manage backend API configuration, GPU acceleration preferences, and app themes."
            icon={Settings}
            moduleKey="settings"
          />
        );
      default:
        return <ProjectsView onSelectProject={handleSelectProject} />;
    }
  };

  return (
    <div style={{ display: 'flex', width: '100vw', height: '100vh', overflow: 'hidden' }}>
      <Sidebar activeTab={activeTab} onSelectTab={setActiveTab} />
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
        <Header title={activeTab.toUpperCase()} />
        <main style={{ flex: 1, overflowY: 'auto', background: 'var(--bg-primary)' }}>
          {renderContent()}
        </main>
      </div>
    </div>
  );
}

export default App;
