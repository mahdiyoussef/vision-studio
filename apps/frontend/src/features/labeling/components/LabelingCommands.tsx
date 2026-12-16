import { useEffect, useRef, useState } from 'react';
import { Button } from '@/shared/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/shared/components/ui/dialog';
import {
  defaultLabelingShortcuts, formatLabelingChord, labelingChord, labelingCommandIds, labelingCommandNames,
  shortcutConflict, writeLabelingShortcuts, type LabelingCommand, type LabelingShortcuts,
} from '../lib/labelingShortcuts';

type Command = { id?: LabelingCommand; label: string; enabled: boolean; run: () => void };

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onCloseFocus: () => void;
  commands: Command[];
  shortcuts: LabelingShortcuts;
  onShortcutsChange: (shortcuts: LabelingShortcuts) => void;
}

const focusStyle = 'focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-400';

export function LabelingCommands({ open, onOpenChange, onCloseFocus, commands, shortcuts, onShortcutsChange }: Props) {
  const [query, setQuery] = useState('');
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(shortcuts);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const search = useRef<HTMLInputElement>(null);
  const firstShortcut = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (open) (editing ? firstShortcut : search).current?.focus();
  }, [editing, open]);
  const matches = commands.filter(({ label }) => label.toLowerCase().includes(query.trim().toLowerCase()));

  const close = () => {
    if (saving) return;
    onOpenChange(false);
    setQuery('');
    setEditing(false);
    setError('');
  };

  const activate = (command: Command) => {
    if (!command.enabled) return;
    close();
    command.run();
  };

  const saveShortcuts = async () => {
    setSaving(true);
    try {
      await writeLabelingShortcuts(draft);
      onShortcutsChange(draft);
      setEditing(false);
      setError('');
    } catch {
      setError('Could not save keyboard shortcuts.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={(next) => { if (!next) close(); }}>
      <DialogContent className="border-slate-700 bg-slate-900 text-slate-100"
        onOpenAutoFocus={(event) => { event.preventDefault(); search.current?.focus(); }}
        onCloseAutoFocus={(event) => { event.preventDefault(); onCloseFocus(); }}>
        <DialogTitle>Labeling commands</DialogTitle>
        <DialogDescription className="text-xs text-slate-300">
          {editing ? 'Focus a shortcut field and press Ctrl or Cmd with a letter. Add Shift for another binding.' : 'Search for an action or press Tab to browse.'}
        </DialogDescription>
        {editing ? (
          <div className="space-y-2">
            {labelingCommandIds.map((id) => (
              <label key={id} className="flex items-center justify-between gap-2 text-xs">
                <span>{labelingCommandNames[id]}</span>
                <input ref={id === 'commands' ? firstShortcut : undefined} readOnly value={formatLabelingChord(draft[id])}
                  className={`w-36 rounded border border-slate-700 bg-slate-950 p-2 font-mono ${focusStyle}`}
                  onKeyDown={(event) => {
                    const chord = labelingChord(event.nativeEvent);
                    if (!chord || saving) return;
                    event.preventDefault();
                    const conflict = shortcutConflict(draft, id, chord);
                    setError(conflict ?? '');
                    if (!conflict) setDraft({ ...draft, [id]: chord });
                  }} />
              </label>
            ))}
            {error && <p role="alert" className="text-xs text-amber-200">{error}</p>}
            <div className="flex flex-wrap gap-2 pt-2">
              <Button size="sm" disabled={saving} onClick={() => void saveShortcuts()}>Save shortcuts</Button>
              <Button size="sm" variant="outline" disabled={saving} onClick={() => { setDraft({ ...defaultLabelingShortcuts }); setError(''); }}>Restore defaults</Button>
              <Button size="sm" variant="ghost" disabled={saving} onClick={() => { setEditing(false); setError(''); }}>Back to commands</Button>
            </div>
          </div>
        ) : (
          <>
            <label className="space-y-1 text-xs">
              <span>Find a command</span>
              <input ref={search} type="search" value={query} onChange={(event) => setQuery(event.target.value)}
                className={`block w-full rounded border border-slate-700 bg-slate-950 p-2 ${focusStyle}`}
                onKeyDown={(event) => {
                  if (event.key !== 'Enter' || event.nativeEvent.isComposing) return;
                  const first = matches.find((command) => command.enabled);
                  if (first) { event.preventDefault(); activate(first); }
                }} />
            </label>
            <ul className="max-h-60 space-y-1 overflow-y-auto">
              {matches.map((command) => (
                <li key={command.label}>
                  <button type="button" disabled={!command.enabled} onClick={() => activate(command)}
                    className={`flex w-full justify-between gap-3 rounded px-2 py-1.5 text-left text-xs hover:bg-slate-800 disabled:text-slate-500 ${focusStyle}`}>
                    {command.label}
                    {command.id && <kbd className="shrink-0 text-brand-200">{formatLabelingChord(shortcuts[command.id])}</kbd>}
                  </button>
                </li>
              ))}
            </ul>
            {!matches.length && <p className="text-xs text-slate-400">No matching commands.</p>}
            <Button size="sm" variant="outline" onClick={() => { setEditing(true); setDraft(shortcuts); }}>Configure shortcuts</Button>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
