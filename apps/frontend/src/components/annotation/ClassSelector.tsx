import React from 'react';
import { ProjectClass } from '@vision-studio/shared-types';
import { Tag } from 'lucide-react';

interface ClassSelectorProps {
  classes: ProjectClass[];
  activeClassId: string;
  onSelectClass: (classId: string) => void;
}

export const ClassSelector: React.FC<ClassSelectorProps> = ({
  classes,
  activeClassId,
  onSelectClass,
}) => {
  return (
    <div role="group" aria-label="Annotation classes"
      onKeyDown={(event) => {
        if (event.nativeEvent.isComposing || event.ctrlKey || event.altKey || event.metaKey || !/^[1-9]$/.test(event.key)) return;
        const selected = classes[Number(event.key) - 1];
        if (selected) {
          event.preventDefault();
          onSelectClass(selected.id);
        }
      }}
      className="flex items-center gap-2 p-2 bg-slate-900/90 border border-slate-800 rounded-lg overflow-x-auto max-w-full min-w-0">
      <div className="flex items-center gap-1 text-xs text-slate-400 font-medium px-2">
        <Tag className="h-3.5 w-3.5 text-brand-400" />
        <span>Classes</span>
      </div>

      <div className="flex items-center gap-1.5">
        {classes.map((cls, idx) => {
          const isActive = cls.id === activeClassId;
          const shortcutKey = idx < 9 ? idx + 1 : null;

          return (
            <button
              key={cls.id}
              aria-pressed={isActive}
              aria-keyshortcuts={shortcutKey?.toString()}
              onClick={() => onSelectClass(cls.id)}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-colors border ${
                isActive
                  ? 'bg-slate-800 text-slate-100 border-slate-600 ring-1 ring-brand-500/50'
                  : 'bg-slate-900/60 text-slate-400 border-slate-800 hover:bg-slate-800/80 hover:text-slate-200'
              }`}
            >
              <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: cls.color }} />
              <span>{cls.name}</span>
              {shortcutKey && (
                <span aria-hidden="true" className="ml-1 text-[11px] font-mono px-1 py-0.2 bg-slate-950/70 text-slate-400 rounded border border-slate-800">
                  {shortcutKey}
                </span>
              )}
            </button>
          );
        })}
      </div>
    </div>
  );
};
