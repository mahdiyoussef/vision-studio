import React, { useEffect } from 'react';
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
  // Bind 1-9 keyboard shortcuts to select classes
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      const num = parseInt(e.key, 10);
      if (!isNaN(num) && num >= 1 && num <= classes.length) {
        onSelectClass(classes[num - 1].id);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [classes, onSelectClass]);

  return (
    <div className="flex items-center gap-2 p-2 bg-slate-900/90 border border-slate-800 rounded-lg overflow-x-auto">
      <div className="flex items-center gap-1 text-xs text-slate-400 font-medium px-2">
        <Tag className="h-3.5 w-3.5 text-blue-400" />
        <span>Classes:</span>
      </div>

      <div className="flex items-center gap-1.5">
        {classes.map((cls, idx) => {
          const isActive = cls.id === activeClassId;
          const shortcutKey = idx < 9 ? idx + 1 : null;

          return (
            <button
              key={cls.id}
              onClick={() => onSelectClass(cls.id)}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-all border ${
                isActive
                  ? 'bg-slate-800 text-slate-100 border-slate-600 shadow-sm ring-1 ring-blue-500/50'
                  : 'bg-slate-900/60 text-slate-400 border-slate-800 hover:bg-slate-800/80 hover:text-slate-200'
              }`}
            >
              <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: cls.color }} />
              <span>{cls.name}</span>
              {shortcutKey && (
                <span className="ml-1 text-[10px] font-mono px-1 py-0.2 bg-slate-950/70 text-slate-400 rounded border border-slate-800">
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
