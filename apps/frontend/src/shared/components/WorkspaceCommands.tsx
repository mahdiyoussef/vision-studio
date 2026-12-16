import { useRef, useState } from 'react';
import { ArrowUpRight } from 'lucide-react';
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/shared/components/ui/dialog';
import { navigationLabel, workspaceTabs, type NavItemKey } from './Sidebar';

export function WorkspaceCommands({ onNavigate, onClose }: {
  onNavigate: (tab: NavItemKey) => void;
  onClose: () => void;
}) {
  const [query, setQuery] = useState('');
  const search = useRef<HTMLInputElement>(null);
  const matches = workspaceTabs.filter((tab) => navigationLabel(tab).toLowerCase().includes(query.trim().toLowerCase()));

  return (
    <Dialog open onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogContent onOpenAutoFocus={(event) => {
        event.preventDefault();
        search.current?.focus();
      }}>
        <DialogTitle>Workspace commands</DialogTitle>
        <DialogDescription>Search for a workspace. Press Enter to open the first match or Tab to browse the results.</DialogDescription>
        <label className="grid gap-1 text-sm">Find workspace
          <input className="recipe-select" type="search" ref={search} value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key !== 'Enter' || event.nativeEvent.isComposing || !matches.length) return;
              event.preventDefault();
              onNavigate(matches[0]);
            }} />
        </label>
        {matches.length > 0 ? (
          <ul className="workspace-commands">
            {matches.map((tab) => (
              <li key={tab}><button type="button" onClick={() => onNavigate(tab)}>
                {navigationLabel(tab)} <ArrowUpRight size={14} aria-hidden="true" />
              </button></li>
            ))}
          </ul>
        ) : <p role="status" className="text-sm text-slate-300">No matching workspaces.</p>}
      </DialogContent>
    </Dialog>
  );
}
