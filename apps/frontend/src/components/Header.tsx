import { ChevronRight } from 'lucide-react';
import { HealthIndicator } from './HealthIndicator';

interface HeaderProps {
  title: string;
  projectName?: string;
}

export function Header({ title, projectName }: HeaderProps) {
  return (
    <header className="shell-header">
      <div className="shell-context">
        <span className="shell-context-name" title={projectName}>{projectName ?? 'Workspace'}</span>
        <ChevronRight className="shell-context-divider" size={13} aria-hidden="true" />
        <span className="shell-context-view">{title}</span>
      </div>
      <HealthIndicator />
    </header>
  );
}
