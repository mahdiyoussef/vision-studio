import { Boxes, FlaskConical, FolderOpen, HeartPulse, ListChecks, Map, ScanLine, Settings, SlidersHorizontal, Tags } from 'lucide-react';

const navigation = {
  projects: { label: 'Projects', Icon: FolderOpen },
  'quick-start': { label: 'Quick start', Icon: ListChecks },
  labeling: { label: 'Labeling', Icon: Tags },
  'dataset-doctor': { label: 'Dataset doctor', Icon: HeartPulse },
  augmentation: { label: 'Augmentation', Icon: SlidersHorizontal },
  training: { label: 'Training', Icon: FlaskConical },
  inference: { label: 'Inference', Icon: ScanLine },
  geoai: { label: 'GeoAI map', Icon: Map },
  mlops: { label: 'Runs & models', Icon: Boxes },
  settings: { label: 'Settings', Icon: Settings },
} as const;

export type NavItemKey = keyof typeof navigation;
export const navigationLabel = (tab: NavItemKey) => navigation[tab].label;
export const workspaceTabs = Object.keys(navigation) as NavItemKey[];

const groups: { label: string; items: NavItemKey[] }[] = [
  { label: 'Library', items: ['projects', 'quick-start'] },
  { label: 'Data preparation', items: ['labeling', 'dataset-doctor', 'augmentation'] },
  { label: 'Model development', items: ['training', 'inference', 'mlops'] },
  { label: 'Mapping', items: ['geoai'] },
];

interface SidebarProps {
  activeTab: NavItemKey;
  onSelectTab: (tab: NavItemKey) => void;
}

export function Sidebar({ activeTab, onSelectTab }: SidebarProps) {
  const navButton = (tab: NavItemKey) => {
    const { label, Icon } = navigation[tab];
    return (
      <button
        type="button"
        className="shell-nav-button"
        data-testid={`nav-item-${tab}`}
        aria-current={activeTab === tab ? 'page' : undefined}
        aria-label={label}
        title={label}
        onClick={() => onSelectTab(tab)}
      >
        <Icon size={16} aria-hidden="true" />
        <span>{label}</span>
      </button>
    );
  };

  return (
    <aside className="shell-sidebar">
      <div className="shell-brand" aria-label="Vision Studio">
        <img className="brand-mark" src={`${import.meta.env.BASE_URL}vision-studio.png`} alt="" width={32} height={32} />
        <span>Vision Studio</span>
      </div>
      <nav className="shell-nav" aria-label="Workspace">
        {groups.map(({ label, items }) => (
          <div key={label}>
            <p className="nav-group-label">{label}</p>
            <ul className="shell-nav-group" aria-label={label}>
              {items.map((tab) => <li key={tab}>{navButton(tab)}</li>)}
            </ul>
          </div>
        ))}
      </nav>
      <div className="shell-nav-footer">{navButton('settings')}</div>
    </aside>
  );
}
