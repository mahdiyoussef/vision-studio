import { ChevronRight, Command } from 'lucide-react';
import { HealthIndicator } from '@/shared/components/HealthIndicator';

interface HeaderProps {
  title: string;
  projectName?: string;
  onOpenCommands: () => void;
}

export function Header({ title, projectName, onOpenCommands }: HeaderProps) {
  return (
    <header className="shell-header">
      <div className="shell-context">
        <span className="shell-context-name" title={projectName}>{projectName ?? 'Workspace'}</span>
        <ChevronRight className="shell-context-divider" size={13} aria-hidden="true" />
        <span className="shell-context-view">{title}</span>
      </div>
      <div className="shell-header-actions">
        <button type="button" className="shell-command-button" title="Workspace commands (Ctrl/Cmd + Shift + K)"
          aria-keyshortcuts="Control+Shift+K Meta+Shift+K" onClick={onOpenCommands}>
          <Command size={15} aria-hidden="true" /><span>Commands</span>
        </button>
        <HealthIndicator />
      </div>
    </header>
  );
}
