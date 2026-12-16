import { useEffect, useRef, useState, type KeyboardEvent } from 'react';
import { Crosshair } from 'lucide-react';
import type { ProjectClass } from '@vision-studio/shared-types';
import { Button } from '@/shared/components/ui/button';
import {
  annotationPoints, clampImagePoint, shapeGeometry, shapeTools,
  type CanvasAnnotation, type ImageBounds, type Point, type Shape,
} from '../lib/annotationGeometry';

export interface KeyboardOverlay {
  cursor: Point;
  points: Point[];
  shape: Shape;
  editingId: string;
}

interface Props {
  bounds: ImageBounds;
  annotations: CanvasAnnotation[];
  classes: ProjectClass[];
  activeClassId: string;
  onChange: (next: CanvasAnnotation[]) => void;
  onOverlay: (overlay: KeyboardOverlay | null) => void;
  onDraftChange: (dirty: boolean) => void;
  disabled?: boolean;
  initialAnnotationId?: string;
}

const field = 'w-full rounded border border-slate-700 bg-slate-950 p-2 text-xs text-slate-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-400';
const directions: Record<string, Point> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };

export function KeyboardAnnotationPanel({ bounds, annotations, classes, activeClassId, onChange, onOverlay, onDraftChange, disabled, initialAnnotationId }: Props) {
  const handle = useRef<HTMLDivElement>(null);
  const initial = annotations.find((annotation) => annotation.id === initialAnnotationId);
  const [shape, setShape] = useState<Shape>(initial?.annotation_type ?? 'box');
  const [label, setLabel] = useState(initial?.project_class_id ?? activeClassId);
  const [editingId, setEditingId] = useState(initial?.id ?? '');
  const [points, setPoints] = useState<Point[]>(() => initial ? annotationPoints(initial) : []);
  const [pointIndex, setPointIndex] = useState<number | null>(initial ? 0 : null);
  const [dirty, setDirty] = useState(false);
  const [message, setMessage] = useState('');
  const [x, setX] = useState(() => String(points[0]?.[0] ?? 0));
  const [y, setY] = useState(() => String(points[0]?.[1] ?? 0));
  const cursor = clampImagePoint([Number(x) || 0, Number(y) || 0], bounds);
  const selected = annotations.find((ann) => ann.id === editingId);
  const geometry = shapeGeometry(shape, points, bounds);

  useEffect(() => {
    handle.current?.focus();
    return () => { onOverlay(null); onDraftChange(false); };
  }, [onOverlay, onDraftChange]);

  useEffect(() => {
    onOverlay({ cursor: [cursor[0], cursor[1]], points, shape, editingId });
  }, [cursor[0], cursor[1], points, shape, editingId, onOverlay]);

  const markDirty = (value: boolean) => {
    setDirty(value);
    onDraftChange(value);
  };

  const moveCursor = ([nextX, nextY]: Point) => {
    setX(String(nextX));
    setY(String(nextY));
  };

  const resetEditor = (id = '') => {
    const annotation = annotations.find((ann) => ann.id === id);
    const vertices = annotation ? annotationPoints(annotation) : [];
    setEditingId(id);
    setPoints(vertices);
    setPointIndex(annotation ? 0 : null);
    setLabel(annotation?.project_class_id ?? activeClassId);
    if (annotation) setShape(annotation.annotation_type);
    if (vertices[0]) moveCursor(vertices[0]);
    setMessage('');
    markDirty(false);
  };

  const placePoint = () => {
    if (!x.trim() || !y.trim() || !Number.isFinite(Number(x)) || !Number.isFinite(Number(y))) {
      setMessage('Enter both image coordinates.');
      return;
    }
    moveCursor(cursor);
    if (pointIndex !== null) {
      setPoints(points.map((point, index) => index === pointIndex ? cursor : point));
    } else if (points.length === shapeTools[shape].maximum) {
      if (shape === 'polygon' || shape === 'polyline') {
        setMessage('Select a vertex to edit or remove one before adding more.');
        return;
      }
      setPoints([...points.slice(0, -1), cursor]);
    } else {
      setPoints([...points, cursor]);
    }
    setMessage('');
    markDirty(true);
  };

  const removePoint = () => {
    if (!points.length) return;
    setPoints(points.filter((_, index) => index !== (pointIndex ?? points.length - 1)));
    setPointIndex(null);
    markDirty(true);
  };

  const onCrosshairKey = (event: KeyboardEvent<HTMLDivElement>) => {
    if (disabled || event.nativeEvent.isComposing || event.altKey || event.ctrlKey || event.metaKey) return;
    const direction = directions[event.key];
    if (direction) {
      const step = event.shiftKey ? 10 : 1;
      moveCursor(clampImagePoint([cursor[0] + direction[0] * step, cursor[1] + direction[1] * step], bounds));
    } else if (event.key === 'Enter' && !event.repeat) {
      placePoint();
    } else if (event.key === 'Backspace') {
      removePoint();
    } else if (event.key === 'Escape') {
      resetEditor(editingId);
    } else {
      return;
    }
    event.preventDefault();
  };

  const applyShape = () => {
    if (!geometry || !label) return;
    const next: CanvasAnnotation = {
      id: selected?.id ?? crypto.randomUUID(),
      project_class_id: label,
      annotation_type: shape,
      is_model_generated: selected?.is_model_generated,
      ...geometry,
    };
    onChange(selected ? annotations.map((ann) => ann.id === selected.id ? next : ann) : [...annotations, next]);
    resetEditor();
    setMessage(selected ? 'Annotation updated.' : 'Annotation added.');
    handle.current?.focus();
  };

  return (
    <section aria-label="Keyboard annotation editor" className="w-64 shrink-0 overflow-y-auto border-l border-slate-800 bg-slate-900 p-4 text-xs">
      <h2 className="mb-3 flex items-center gap-2 font-semibold text-slate-100"><Crosshair className="h-4 w-4 text-brand-300" /> Keyboard geometry</h2>
      <fieldset className="space-y-3" disabled={disabled}>
        <label className="block space-y-1 text-slate-300">
          <span>Annotation</span>
          <select className={field} value={editingId} disabled={dirty} onChange={(e) => resetEditor(e.target.value)}>
            <option value="">New annotation</option>
            {annotations.map((ann, index) => <option key={ann.id} value={ann.id}>
              {index + 1}. {classes.find((cls) => cls.id === ann.project_class_id)?.name ?? 'Unknown class'} · {ann.annotation_type}
            </option>)}
          </select>
        </label>
        <div className="grid grid-cols-2 gap-2">
          <label className="space-y-1 text-slate-300"><span>Shape</span>
            <select className={field} value={shape} disabled={!!editingId || dirty} onChange={(e) => {
              setShape(e.target.value as Shape);
              setPoints([]);
              setPointIndex(null);
              markDirty(false);
            }}>
              {Object.entries(shapeTools).map(([id, tool]) => <option key={id} value={id}>{tool.label}</option>)}
            </select>
          </label>
          <label className="space-y-1 text-slate-300"><span>Label</span>
            <select className={field} value={label} onChange={(e) => { setLabel(e.target.value); markDirty(true); }}>
              <option value="" disabled>Choose label</option>
              {classes.map((cls) => <option key={cls.id} value={cls.id}>{cls.name}</option>)}
            </select>
          </label>
        </div>
        <div ref={handle} tabIndex={disabled ? -1 : 0} role="group" aria-label="Image crosshair" aria-describedby="annotation-crosshair-help"
          onKeyDown={onCrosshairKey}
          className="rounded-md border border-brand-400/30 bg-brand-950/30 px-3 py-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand-400">
          <span className="text-brand-300">Image crosshair</span>
          <span className="mt-1 block font-mono tabular-nums text-slate-100">{cursor[0]}, {cursor[1]} px</span>
        </div>
        <p id="annotation-crosshair-help" className="leading-relaxed text-slate-400">
          Arrow keys move 1 px. Hold Shift for 10 px. Enter places a point. Backspace removes a point. Escape resets the shape.
        </p>
        <div className="grid grid-cols-2 gap-2">
          <label className="space-y-1 text-slate-300"><span>X coordinate</span>
            <input className={field} type="number" min={0} max={bounds.width} step="any" value={x} onChange={(e) => setX(e.target.value)} />
          </label>
          <label className="space-y-1 text-slate-300"><span>Y coordinate</span>
            <input className={field} type="number" min={0} max={bounds.height} step="any" value={y} onChange={(e) => setY(e.target.value)} />
          </label>
        </div>
        <label className="block space-y-1 text-slate-300">
          <span>Point to edit</span>
          <select className={field} value={pointIndex ?? ''} onChange={(e) => {
            const index = e.target.value === '' ? null : Number(e.target.value);
            setPointIndex(index);
            if (index !== null) moveCursor(points[index]);
          }}>
            <option value="">Add point</option>
            {points.map(([px, py], index) => <option key={index} value={index}>{index + 1}. {Math.round(px)}, {Math.round(py)}</option>)}
          </select>
        </label>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" onClick={placePoint}>{pointIndex === null ? 'Place point' : 'Move point'}</Button>
          <Button size="sm" variant="outline" disabled={!points.length} onClick={removePoint}>Remove point</Button>
          <Button size="sm" disabled={!geometry || !label || !dirty} onClick={applyShape}>Apply shape</Button>
          <Button size="sm" variant="ghost" disabled={!dirty} onClick={() => resetEditor(editingId)}>Reset shape</Button>
          {selected && <Button size="sm" variant="ghost" disabled={dirty} onClick={() => {
            onChange(annotations.filter((ann) => ann.id !== selected.id));
            resetEditor();
            setMessage('Annotation removed. Undo restores it.');
            handle.current?.focus();
          }}>Delete annotation</Button>}
        </div>
        <p role="status" className="min-h-5 leading-relaxed text-slate-300">
          {message || `${points.length} ${points.length === 1 ? 'point' : 'points'} · ${shapeTools[shape].minimum} required`}
        </p>
      </fieldset>
    </section>
  );
}
