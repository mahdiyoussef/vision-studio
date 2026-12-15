export const defaultLabelingShortcuts = {
  commands: 'mod+k',
  save: 'mod+s',
  undo: 'mod+z',
  redo: 'mod+shift+z',
  previous: 'mod+shift+j',
  next: 'mod+shift+l',
  saveNext: 'mod+shift+s',
} as const;

export type LabelingCommand = keyof typeof defaultLabelingShortcuts;
export type LabelingShortcuts = Record<LabelingCommand, string>;
export const labelingCommandIds = Object.keys(defaultLabelingShortcuts) as LabelingCommand[];

export const labelingCommandNames: Record<LabelingCommand, string> = {
  commands: 'Open commands',
  save: 'Save annotations',
  undo: 'Undo',
  redo: 'Redo',
  previous: 'Previous image',
  next: 'Next image',
  saveNext: 'Save and next',
};

const shortcutPattern = /^mod\+(?:shift\+)?[a-z]$/;
const reserved = new Set(['mod+q', 'mod+w', 'mod+r', 'mod+n', 'mod+t', 'mod+shift+w', 'mod+shift+r', 'mod+shift+k']);

export function labelingChord(event: Pick<KeyboardEvent, 'altKey' | 'ctrlKey' | 'metaKey' | 'shiftKey' | 'key' | 'isComposing'>) {
  if (!(event.metaKey || event.ctrlKey) || event.altKey || event.isComposing || !/^[a-z]$/i.test(event.key)) return null;
  return `mod+${event.shiftKey ? 'shift+' : ''}${event.key.toLowerCase()}`;
}

export function shortcutConflict(shortcuts: LabelingShortcuts, command: LabelingCommand, chord: string) {
  if (!shortcutPattern.test(chord) || reserved.has(chord)) return 'Choose a shortcut the application can use.';
  const other = labelingCommandIds.find((id) => id !== command && shortcuts[id] === chord);
  return other ? `That shortcut is assigned to ${labelingCommandNames[other]}.` : null;
}

export function formatLabelingChord(chord: string) {
  return chord.replace('mod', 'Ctrl/Cmd').replace('shift', 'Shift').replace(/([a-z])$/i, (key) => key.toUpperCase()).split('+').join(' + ');
}

const storageKey = 'visionstudio.labeling-shortcuts.v1';

export async function readLabelingShortcuts(): Promise<LabelingShortcuts> {
  const value = window.localStorage.getItem(storageKey);
  if (!value) return { ...defaultLabelingShortcuts };
  const parsed = JSON.parse(value) as LabelingShortcuts;
  if (!parsed || labelingCommandIds.some((id) => typeof parsed[id] !== 'string' || shortcutConflict(parsed, id, parsed[id]))) {
    throw new Error('The labeling shortcuts could not be read.');
  }
  return parsed;
}

export async function writeLabelingShortcuts(shortcuts: LabelingShortcuts): Promise<void> {
  window.localStorage.setItem(storageKey, JSON.stringify(shortcuts));
}
