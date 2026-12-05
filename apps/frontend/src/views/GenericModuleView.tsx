import React from 'react';
import { LucideIcon } from 'lucide-react';

interface GenericModuleViewProps {
  title: string;
  description: string;
  icon: LucideIcon;
  moduleKey: string;
}

export const GenericModuleView: React.FC<GenericModuleViewProps> = ({
  title,
  description,
  icon: Icon,
  moduleKey,
}) => {
  return (
    <div style={{ padding: '24px', display: 'flex', flexDirection: 'column', gap: '20px' }}>
      <div>
        <h2 style={{ fontSize: '20px', fontWeight: 600 }}>{title}</h2>
        <p style={{ fontSize: '13px', color: 'var(--text-secondary)' }}>{description}</p>
      </div>

      <div
        className="glass-panel"
        style={{
          padding: '48px',
          textAlign: 'center',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          gap: '12px',
        }}
      >
        <Icon size={48} style={{ color: 'var(--text-muted)' }} />
        <h3 style={{ fontSize: '16px', fontWeight: 600 }}>{title} Module Ready</h3>
        <p style={{ fontSize: '13px', color: 'var(--text-secondary)', maxWidth: '440px' }}>
          Module `{moduleKey}` initialized cleanly. Features for this module will be populated in upcoming sprint backlogs.
        </p>
      </div>
    </div>
  );
};
