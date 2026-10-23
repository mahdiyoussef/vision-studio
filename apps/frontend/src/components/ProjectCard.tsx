import React from 'react';
import { Project } from '@vision-studio/shared-types';
import { Card, CardHeader, CardTitle, CardDescription, CardContent, CardFooter } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Folder, Trash2, Calendar, Image as ImageIcon, ArrowRight } from 'lucide-react';

interface ProjectCardProps {
  project: Project;
  onOpen: (project: Project) => void;
  onDelete: (project: Project) => void;
}

const TASK_BADGE_VARIANTS: Record<string, string> = {
  detection: 'border-blue-500/30 bg-blue-500/10 text-blue-400',
  segmentation: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-400',
  classification: 'border-purple-500/30 bg-purple-500/10 text-purple-400',
  pose: 'border-amber-500/30 bg-amber-500/10 text-amber-400',
  obb: 'border-cyan-500/30 bg-cyan-500/10 text-cyan-400',
};

export const ProjectCard: React.FC<ProjectCardProps> = ({ project, onOpen, onDelete }) => {
  const formattedDate = new Date(project.created_at).toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  });

  return (
    <Card
      data-testid={`project-card-${project.id}`}
      className="bg-slate-900/70 border-slate-800 hover:border-slate-700 transition-all flex flex-col justify-between"
    >
      <CardHeader className="pb-3">
        <div className="flex items-start justify-between gap-2">
          <div className="flex items-center gap-2">
            <div className="p-2 rounded-md bg-slate-800 text-blue-400">
              <Folder className="h-5 w-5" />
            </div>
            <div>
              <CardTitle className="text-base font-bold text-slate-100 line-clamp-1">{project.name}</CardTitle>
              <div className="flex items-center gap-2 mt-1">
                <Badge
                  variant="outline"
                  className={`text-[11px] font-mono capitalize px-2 py-0.5 ${
                    TASK_BADGE_VARIANTS[project.task_type] || 'border-slate-700 bg-slate-800 text-slate-300'
                  }`}
                >
                  {project.task_type}
                </Badge>
              </div>
            </div>
          </div>

          <Button
            variant="ghost"
            size="sm"
            data-testid={`btn-delete-project-${project.id}`}
            onClick={(e) => {
              e.stopPropagation();
              onDelete(project);
            }}
            className="text-slate-500 hover:text-rose-400 hover:bg-rose-500/10 h-8 w-8 p-0"
          >
            <Trash2 className="h-4 w-4" />
          </Button>
        </div>

        {project.description && (
          <CardDescription className="text-xs text-slate-400 mt-2 line-clamp-2">
            {project.description}
          </CardDescription>
        )}
      </CardHeader>

      <CardContent className="py-2 space-y-3">
        <div className="flex items-center justify-between text-xs text-slate-400 pt-2 border-t border-slate-800/80">
          <div className="flex items-center gap-1.5">
            <ImageIcon className="h-3.5 w-3.5 text-slate-500" />
            <span>{project.media_count || 0} Assets</span>
          </div>

          <div className="flex items-center gap-1.5">
            <Calendar className="h-3.5 w-3.5 text-slate-500" />
            <span>{formattedDate}</span>
          </div>
        </div>

        <div className="flex flex-wrap gap-1.5 pt-1">
          {project.classes.slice(0, 4).map((cls, idx) => (
            <span
              key={idx}
              className="text-[11px] px-2 py-0.5 rounded-full font-mono font-medium flex items-center gap-1 bg-slate-800/90 text-slate-300 border border-slate-700/60"
            >
              <span className="w-2 h-2 rounded-full" style={{ backgroundColor: cls.color }} />
              {cls.name}
            </span>
          ))}
          {project.classes.length > 4 && (
            <span className="text-[11px] px-2 py-0.5 rounded-full bg-slate-800 text-slate-400 border border-slate-700/50">
              +{project.classes.length - 4} more
            </span>
          )}
        </div>
      </CardContent>

      <CardFooter className="pt-3 pb-4">
        <Button
          onClick={() => onOpen(project)}
          size="sm"
          className="w-full bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 text-xs font-medium"
        >
          Open Workspace <ArrowRight className="h-3.5 w-3.5 ml-1.5" />
        </Button>
      </CardFooter>
    </Card>
  );
};
