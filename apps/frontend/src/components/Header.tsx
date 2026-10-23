import React from 'react';
import { HealthIndicator } from './HealthIndicator';

interface HeaderProps {
  title: string;
}

export const Header: React.FC<HeaderProps> = ({ title }) => {
  return (
    <header
      style={{
        height: '56px',
        background: 'var(--bg-secondary)',
        borderBottom: '1px solid var(--border-color)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        padding: '0 24px',
      }}
    >
      <h1 style={{ fontSize: '16px', fontWeight: 600, color: '#f8fafc' }}>
        {title}
      </h1>
      
      <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
        <HealthIndicator />
      </div>
    </header>
  );
};
