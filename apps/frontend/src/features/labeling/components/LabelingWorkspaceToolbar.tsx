import type { ComponentProps } from 'react';
import type { ProjectClass } from '@vision-studio/shared-types';
import { Square, Pentagon, Circle, Dot, Minus, Spline, Hand, MousePointer, Save, Download, ShieldAlert, FileCode, ScanLine, Video, Search } from 'lucide-react';
import { Button } from '@/shared/components/ui/button';
import { shapeTools } from '@/features/labeling/lib/annotationGeometry';
import type { AnnotationTool } from './AnnotationCanvas';
import { AutoLabelPanel } from './AutoLabelPanel';
import { ClassSelector } from './ClassSelector';

const drawingTools = [
  { id: 'select', label: 'Select', Icon: MousePointer },
  { id: 'box', label: shapeTools.box.label, Icon: Square },
  { id: 'polygon', label: shapeTools.polygon.label, Icon: Pentagon },
  { id: 'circle', label: shapeTools.circle.label, Icon: Circle },
  { id: 'point', label: shapeTools.point.label, Icon: Dot },
  { id: 'line', label: shapeTools.line.label, Icon: Minus },
  { id: 'polyline', label: shapeTools.polyline.label, Icon: Spline },
  { id: 'pan', label: 'Pan', Icon: Hand },
] as const;

interface Props {
  classes: ProjectClass[];
  activeClassId: string;
  activeTool: AnnotationTool;
  keyboardDraft: boolean;
  mouseDraft: boolean;
  geometryDraft: boolean;
  busy: boolean;
  canEdit: boolean;
  canSave: boolean;
  dirty: boolean;
  samDisabled: boolean;
  downloadDisabled: boolean;
  setActiveTool: (tool: AnnotationTool) => void;
  setActiveClassId: (id: string) => void;
  onRunSamWand: () => void;
  onOpenCamera: () => void;
  onOpenSearch: () => void;
  onOpenLinter: () => void;
  onImportLabels: () => void;
  onDownloadLabels: () => void;
  onAutoLabel: ComponentProps<typeof AutoLabelPanel>['onRequest'];
  onSave: () => void;
  onExport: () => void;
}

export function LabelingWorkspaceToolbar({
  classes, activeClassId, activeTool, keyboardDraft, mouseDraft, geometryDraft, busy, canEdit, canSave, dirty,
  samDisabled, downloadDisabled, setActiveTool, setActiveClassId, onRunSamWand, onOpenCamera, onOpenSearch,
  onOpenLinter, onImportLabels, onDownloadLabels, onAutoLabel, onSave, onExport,
}: Props) {
  return (
    <div className="labeling-toolbar">
      <div className="labeling-tool-selection">
        {/* Annotation Tool Modes */}
        <div className="shape-tools mouse-shape-tools" role="group" aria-label="Drawing tools">
          {drawingTools.map(({ id, label, Icon }) => (
            <button key={id} type="button" data-testid={`tool-${id}`} title={label}
              disabled={busy || keyboardDraft || (mouseDraft && activeTool !== id)}
              className={activeTool === id ? 'is-active' : ''}
              aria-pressed={activeTool === id} onClick={() => setActiveTool(id)}>
              <Icon size={14} aria-hidden="true" />
              <span>{label}</span>
            </button>
          ))}
        </div>

        {/* Class Selector Bar */}
        <ClassSelector
          classes={classes}
          activeClassId={activeClassId}
          onSelectClass={setActiveClassId}
        />
      </div>

      <div className="labeling-toolbar-actions">
        <Button
          variant="outline"
          size="sm"
          onClick={onRunSamWand}
          disabled={samDisabled}
          title="SAM 2: Auto-Segment foreground object at center"
        >
          <ScanLine className="h-3.5 w-3.5 mr-1" />
          SAM 2 segment
        </Button>

        <Button
          variant="outline"
          size="sm"
          onClick={onOpenCamera}
          title="Connect RTSP / IP Camera and grab frames"
        >
          <Video className="h-3.5 w-3.5" /> RTSP cameras
        </Button>

        <Button
          variant="outline"
          size="sm"
          onClick={onOpenSearch}
          title="Local Semantic Image Search & Clustering (F20)"
        >
          <Search className="h-3.5 w-3.5" /> Semantic search
        </Button>

        <Button
          variant="outline"
          size="sm"
          onClick={onOpenLinter}
          title="Audit dataset annotations for bugs and noise"
        >
          <ShieldAlert className="h-3.5 w-3.5" /> Quality linter
        </Button>

        <Button
          variant="outline"
          size="sm"
          onClick={onImportLabels}
          disabled={!canSave || dirty}
          className="border-slate-700 text-slate-300 hover:bg-slate-800 text-xs"
          title="Import LabelMe JSON, Pascal VOC, or CVAT XML"
        >
          <FileCode className="h-3.5 w-3.5 mr-1" /> Import labels
        </Button>
        <Button variant="outline" size="sm" disabled={downloadDisabled}
          title="Download saved annotations for this image"
          onClick={onDownloadLabels}>
          <Download size={14} aria-hidden="true" /> LabelMe JSON
        </Button>

        <AutoLabelPanel disabled={!canEdit || geometryDraft} canApply={canSave && !dirty} onRequest={onAutoLabel} />
        <Button
          data-testid="btn-save-annotations"
          size="sm"
          onClick={onSave}
          disabled={!canSave}
        >
          <Save className="h-3.5 w-3.5 mr-1.5" /> Save Annotations
        </Button>

        <Button
          data-testid="btn-open-export"
          size="sm"
          variant="outline"
          onClick={onExport}
        >
          <Download className="h-3.5 w-3.5 mr-1.5" /> Export Dataset
        </Button>
      </div>
    </div>
  );
}
