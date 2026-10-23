import React from 'react';
import { FolderKanban, Tag, SlidersHorizontal, PlayCircle, Eye, BarChart3, Settings } from 'lucide-react';

export type NavItemKey = 'projects' | 'labeling' | 'augmentation' | 'training' | 'inference' | 'mlops' | 'settings';

interface SidebarProps {
  activeTab: NavItemKey;
  onSelectTab: (tab: NavItemKey) => void;
}

export const Sidebar: React.FC<SidebarProps> = ({ activeTab, onSelectTab }) => {
  const navItems: { key: NavItemKey; label: string; icon: React.ReactNode }[] = [
    { key: 'projects', label: 'Projects', icon: <FolderKanban size={18} /> },
    { key: 'labeling', label: 'Labeling Studio', icon: <Tag size={18} /> },
    { key: 'augmentation', label: 'Augmentation', icon: <SlidersHorizontal size={18} /> },
    { key: 'training', label: 'Training Console', icon: <PlayCircle size={18} /> },
    { key: 'inference', label: 'Inference Playground', icon: <Eye size={18} /> },
    { key: 'mlops', label: 'MLOps & Explorer', icon: <BarChart3 size={18} /> },
  ];

  return (
    <aside
      style={{
        width: '240px',
        height: '100%',
        background: 'var(--bg-secondary)',
        borderRight: '1px solid var(--border-color)',
        display: 'flex',
        flexDirection: 'column',
        padding: '16px 12px',
        gap: '8px',
        userSelect: 'none',
      }}
    >
      <div style={{ padding: '8px 12px', marginBottom: '12px', display: 'flex', alignItems: 'center', gap: '10px' }}>
        <div
          style={{
            width: '32px',
            height: '32px',
            borderRadius: '8px',
            background: 'linear-gradient(135deg, #3b82f6 0%, #06b6d4 100%)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            color: '#fff',
            fontWeight: 'bold',
            fontSize: '16px',
            boxShadow: '0 0 12px rgba(59, 130, 246, 0.4)',
          }}
        >
          CV
        </div>
        <div>
          <div style={{ fontWeight: 700, fontSize: '15px', color: '#f8fafc', letterSpacing: '-0.02em' }}>
            CV Studio
          </div>
          <div style={{ fontSize: '11px', color: 'var(--text-muted)' }}>Computer Vision MLOps</div>
        </div>
      </div>

      <nav style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: '4px' }}>
        {navItems.map((item) => {
          const isActive = activeTab === item.key;
          return (
            <button
              key={item.key}
              data-testid={`nav-item-${item.key}`}
              onClick={() => onSelectTab(item.key)}

              style={{
                display: 'flex',
                alignItems: 'center',
                gap: '12px',
                padding: '10px 14px',
                borderRadius: 'var(--radius-sm)',
                border: 'none',
                background: isActive ? 'rgba(59, 130, 246, 0.15)' : 'transparent',
                color: isActive ? '#60a5fa' : 'var(--text-secondary)',
                fontWeight: isActive ? 600 : 400,
                fontSize: '13px',
                cursor: 'pointer',
                transition: 'all 0.2s ease',
                textAlign: 'left',
              }}
            >
              {item.icon}
              <span>{item.label}</span>
            </button>
          );
        })}
      </nav>

      <div style={{ borderTop: '1px solid var(--border-color)', paddingTop: '12px' }}>
        <button
          onClick={() => onSelectTab('settings')}
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '12px',
            padding: '10px 14px',
            width: '100%',
            borderRadius: 'var(--radius-sm)',
            border: 'none',
            background: activeTab === 'settings' ? 'rgba(59, 130, 246, 0.15)' : 'transparent',
            color: activeTab === 'settings' ? '#60a5fa' : 'var(--text-muted)',
            fontSize: '13px',
            cursor: 'pointer',
          }}
        >
          <Settings size={18} />
          <span>Settings</span>
        </button>
      </div>
    </aside>
  );
};
