import type { ReactNode } from 'react';

interface WorkspaceHeadingProps {
  title: string;
  description?: string;
  actions?: ReactNode;
}

export function WorkspaceHeading({ title, description, actions }: WorkspaceHeadingProps) {
  return (
    <header className="workspace-heading">
      <div>
        <h1>{title}</h1>
        {description && <p>{description}</p>}
      </div>
      {actions && <div className="workspace-actions">{actions}</div>}
    </header>
  );
}
