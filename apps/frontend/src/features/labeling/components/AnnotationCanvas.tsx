import { useEffect, useId, useRef, useState, type PointerEvent } from 'react';
import { Stage, Layer, Group, Rect, Circle, Line, Image as KonvaImage } from 'react-konva';
import type Konva from 'konva';
import type { ProjectClass } from '@vision-studio/shared-types';
import { Button } from '@/shared/components/ui/button';
import {
  annotationPoints, clampCircleEdge, clampImagePoint, nearestEdgePoint, shapeGeometry, shapeTools, translateShape,
  type CanvasAnnotation, type Point, type Shape,
} from '../lib/annotationGeometry';
import type { KeyboardOverlay } from './KeyboardAnnotationPanel';

export type { CanvasAnnotation } from '../lib/annotationGeometry';
export type AnnotationTool = Shape | 'select' | 'pan';

interface Props {
  imageUrl: string;
  classes: ProjectClass[];
  activeClassId: string;
  activeTool: AnnotationTool;
  annotations: CanvasAnnotation[];
  onAnnotationsChange: (annotations: CanvasAnnotation[]) => void;
  onPointerDraftChange?: (draft: boolean) => void;
  keyboardOverlay?: KeyboardOverlay | null;
  disabled?: boolean;
}

type Drag = ({ kind: 'pan'; start: Point; origin: Point } |
  { kind: 'draw'; start: Point; shape: 'box' | 'circle' | 'line' } |
  { kind: 'move'; start: Point; annotation: CanvasAnnotation } |
  { kind: 'vertex'; index: number; annotation: CanvasAnnotation }) & { screenStart: Point };

const dist = (a: Point, b: Point) => Math.hypot(a[0] - b[0], a[1] - b[1]);

function VisiblePath({ points, stroke, closed, fill, id, dashed = false, draft = false, selected = false, hitWidth }: {
  points: number[]; stroke: string; closed?: boolean; fill?: string; id?: string;
  dashed?: boolean; draft?: boolean; selected?: boolean; hitWidth?: number;
}) {
  const width = selected ? 3.5 : 2.5;
  const line = { points, closed, lineCap: 'round' as const, lineJoin: 'round' as const, strokeScaleEnabled: false,
    dash: dashed ? [7, 5] : undefined };
  return <>
    <Line {...line} stroke="#0b121e" strokeWidth={width + (draft ? 5 : 7)} listening={false} />
    {!draft && <Line {...line} stroke="#fff8ef" strokeWidth={width + 4} listening={false} />}
    <Line {...line} id={id} stroke={draft ? '#fff8ef' : stroke} strokeWidth={width} fill={fill}
      hitStrokeWidth={hitWidth} listening={Boolean(id)} />
  </>;
}

function DraftVertex({ point: [x, y], scale, closes }: { point: Point; scale: number; closes?: boolean }) {
  return <Circle x={x} y={y} radius={(closes ? 6 : 4) / scale} stroke="#0b121e"
    strokeWidth={2.5} strokeScaleEnabled={false} fill={closes ? '#a2c5a9' : '#fff8ef'} listening={false} />;
}

function ShapeMark({ annotation, stroke, scale, selected = false, draft = false }: {
  annotation: Pick<CanvasAnnotation, 'annotation_type' | 'coordinates' | 'bbox'> & { id?: string };
  stroke: string; scale: number; selected?: boolean; draft?: boolean;
}) {
  const { x, y, w, h } = annotation.bbox;
  const base = {
    id: annotation.id, stroke, strokeWidth: selected ? 3 : 2, strokeScaleEnabled: false,
    dash: draft ? [5, 4] : undefined, listening: !draft,
  };
  const fill = draft ? undefined : `${stroke}25`;
  const points = (annotation.coordinates.points ?? []).map((point) => Array.isArray(point) ? point : [point.x, point.y]).flat();
  if (annotation.annotation_type === 'box') return <Rect x={x} y={y} width={w} height={h} fill={fill} {...base} />;
  if (annotation.annotation_type === 'circle') return <Circle x={x + w / 2} y={y + h / 2} radius={w / 2} fill={fill} {...base} />;
  if (annotation.annotation_type === 'point') return <Circle x={x} y={y} radius={4 / scale} fill={stroke} {...base} />;
  return <VisiblePath points={points} closed={annotation.annotation_type === 'polygon'}
    fill={annotation.annotation_type === 'polygon' ? fill : undefined}
    id={annotation.id} hitWidth={12 / scale} stroke={stroke} selected={selected} draft={draft} />;
}

export function AnnotationCanvas({
  imageUrl, classes, activeClassId, activeTool, annotations, onAnnotationsChange, onPointerDraftChange, keyboardOverlay, disabled,
}: Props) {
  const container = useRef<HTMLDivElement>(null);
  const stage = useRef<Konva.Stage>(null);
  const drag = useRef<Drag | null>(null);
  const helpId = useId();
  const [viewport, setViewport] = useState({ width: 1000, height: 700 });
  const [image, setImage] = useState<HTMLImageElement | null>(null);
  const [imageError, setImageError] = useState(false);
  const [view, setView] = useState({ scale: 1, x: 0, y: 0 });
  const [points, setPoints] = useState<Point[]>([]);
  const [hover, setHover] = useState<Point | null>(null);
  const [scratch, setScratch] = useState<{ shape: Shape; points: Point[]; id?: string } | null>(null);
  const [panning, setPanning] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedVertex, setSelectedVertex] = useState<number | null>(null);
  const [notice, setNotice] = useState('');

  const { scale } = view;
  const openShape = activeTool === 'polygon' || activeTool === 'polyline' ? activeTool : null;
  const lineStart = activeTool === 'line' ? points[0] : undefined;
  const pending = points.length > 0 || scratch !== null;
  const selected = activeTool === 'select' ? annotations.find(({ id }) => id === selectedId) : undefined;
  const stroke = (label: string) => classes.find(({ id }) => id === label)?.color ?? '#9fbaff';
  const geometry = scratch && shapeGeometry(scratch.shape, scratch.points, image ?? undefined);
  const visibleAnnotations = annotations.map((annotation) => scratch?.id === annotation.id && geometry
    ? { ...annotation, ...geometry } : annotation);
  const visibleSelection = selected && visibleAnnotations.find(({ id }) => id === selected.id);
  const keyboardGeometry = keyboardOverlay && shapeGeometry(keyboardOverlay.shape, keyboardOverlay.points, image ?? undefined);

  useEffect(() => {
    if (!container.current || !window.ResizeObserver) return;
    const observer = new ResizeObserver(([{ contentRect: { width, height } }]) => {
      if (width && height) setViewport({ width, height });
    });
    observer.observe(container.current);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const next = new Image();
    setImage(null);
    setImageError(false);
    next.onload = () => setImage(next);
    next.onerror = () => setImageError(true);
    next.src = imageUrl;
    return () => { next.onload = next.onerror = null; };
  }, [imageUrl]);

  const fit = () => {
    if (!image) return;
    const factor = Math.min(viewport.width / image.width, viewport.height / image.height, 1);
    setView({ scale: factor, x: (viewport.width - image.width * factor) / 2, y: (viewport.height - image.height * factor) / 2 });
  };

  // Showing shape actions can change the height below the image. Keep the
  // current view anchored while a shape is being drawn or selected.
  useEffect(fit, [image, viewport.width]);
  useEffect(() => {
    setPoints([]);
    setHover(null);
    setScratch(null);
    setNotice('');
    drag.current = null;
    setPanning(false);
    setSelectedVertex(null);
  }, [activeTool, disabled, imageUrl]);
  useEffect(() => { onPointerDraftChange?.(pending); }, [onPointerDraftChange, pending]);
  useEffect(() => () => onPointerDraftChange?.(false), [onPointerDraftChange]);

  function commit(shape: Shape, vertices: Point[], original?: CanvasAnnotation) {
    if (!image || disabled) return false;
    const next = shapeGeometry(shape, vertices, image);
    const label = original?.project_class_id ?? activeClassId;
    if (!next || !label) {
      setNotice(!label ? 'Choose a class before drawing.' :
        shape === 'polygon' ? 'Use at least three distinct vertices without crossed edges.' : 'That shape needs distinct points inside the image.');
      return false;
    }
    onAnnotationsChange(original
      ? annotations.map((item) => item.id === original.id ? { ...item, ...next } : item)
      : [...annotations, { ...next, id: crypto.randomUUID(), annotation_type: shape, project_class_id: label }]);
    setNotice('');
    return true;
  }

  function finish() {
    if (openShape && commit(openShape, points)) {
      setPoints([]);
      setHover(null);
    }
  }

  function cancel() {
    drag.current = null;
    setPanning(false);
    setPoints([]);
    setHover(null);
    setScratch(null);
    setNotice('');
  }

  function localPoint(event: { clientX: number; clientY: number }): Point {
    const box = container.current!.getBoundingClientRect();
    return [event.clientX - box.left, event.clientY - box.top];
  }

  const imagePoint = ([x, y]: Point): Point => [(x - view.x) / scale, (y - view.y) / scale];

  function zoom(factor: number, [x, y]: Point) {
    setView((previous) => {
      const next = Math.max(.01, Math.min(16, previous.scale * factor));
      return { scale: next, x: x - (x - previous.x) * next / previous.scale, y: y - (y - previous.y) * next / previous.scale };
    });
  }

  function startGesture(event: PointerEvent<HTMLDivElement>) {
    if (!image || !event.isPrimary || (event.button !== 0 && event.button !== 1)) return;
    const local = localPoint(event);
    const point = imagePoint(local);
    container.current?.focus({ preventScroll: true });
    if (event.button === 1 || activeTool === 'pan') {
      event.preventDefault();
      drag.current = { kind: 'pan', start: local, origin: [view.x, view.y], screenStart: local };
      event.currentTarget.setPointerCapture(event.pointerId);
      setPanning(true);
      return;
    }
    if (disabled) return;
    if (activeTool === 'select') {
      const hit = stage.current?.getIntersection({ x: local[0], y: local[1] });
      if (hit?.name() === 'vertex' && selected) {
        const index = Number(hit.id());
        setSelectedVertex(index);
        drag.current = { kind: 'vertex', index, annotation: selected, screenStart: local };
      } else {
        const found = annotations.find(({ id }) => id === hit?.id());
        // Keep an edge editable within the same hit tolerance used to add a vertex.
        if (!found && selected && (selected.annotation_type === 'polygon' || selected.annotation_type === 'polyline') &&
          nearestEdgePoint(annotationPoints(selected), point, selected.annotation_type === 'polygon', 9 / scale)) return;
        setSelectedVertex(null);
        setSelectedId(found?.id ?? null);
        if (found) drag.current = { kind: 'move', start: point, annotation: found, screenStart: local };
      }
      if (drag.current) event.currentTarget.setPointerCapture(event.pointerId);
      return;
    }
    if (dist(point, clampImagePoint(point, image)) > 0) return;
    if (!activeClassId) {
      setNotice(classes.length ? 'Choose a class before drawing.' : 'Add a label class in Settings before drawing.');
      return;
    }
    if (openShape) {
      if (openShape === 'polygon' && points.length >= 3 && dist(point, points[0]) * scale <= 10) {
        finish();
      } else if (points.length && dist(point, points[points.length - 1]) * scale < 3) {
        return;
      } else if (points.length < shapeTools[openShape].maximum) {
        setNotice('');
        setPoints([...points, point]);
      }
    } else if (lineStart) {
      if (dist(lineStart, point) * scale >= 2 && commit('line', [lineStart, point])) {
        setPoints([]);
        setHover(null);
      }
    } else if (activeTool === 'point') {
      commit('point', [point]);
    } else if (activeTool === 'box' || activeTool === 'circle' || activeTool === 'line') {
      drag.current = { kind: 'draw', start: point, shape: activeTool, screenStart: local };
      setScratch({ shape: activeTool, points: [point, point] });
      event.currentTarget.setPointerCapture(event.pointerId);
    }
  }

  function draggedShape(action: Exclude<Drag, { kind: 'pan' }>, point: Point, imageBounds: HTMLImageElement): NonNullable<typeof scratch> {
    if (action.kind === 'draw') {
      const end = clampImagePoint(point, imageBounds);
      return { shape: action.shape, points: [action.start, action.shape === 'circle' ? clampCircleEdge(action.start, end, imageBounds) : end] };
    }
    const { annotation } = action;
    const shape = annotation.annotation_type;
    const vertices = annotationPoints(annotation);
    if (action.kind === 'move' || (shape === 'circle' && action.index === 0)) {
      const start = action.kind === 'move' ? action.start : vertices[0];
      return { shape, id: annotation.id, points: translateShape(vertices, annotation.bbox, [point[0] - start[0], point[1] - start[1]], imageBounds) };
    }
    const end = clampImagePoint(point, imageBounds);
    const next = shape === 'circle' ? clampCircleEdge(vertices[0], end, imageBounds) : end;
    return { shape, id: annotation.id, points: vertices.map((vertex, index) => index === action.index ? next : vertex) };
  }

  function moveGesture(event: PointerEvent<HTMLDivElement>) {
    if (!image) return;
    const local = localPoint(event);
    const action = drag.current;
    if (action?.kind === 'pan') {
      setView({ scale, x: action.origin[0] + local[0] - action.start[0], y: action.origin[1] + local[1] - action.start[1] });
    } else if (action && !disabled && (scratch || dist(local, action.screenStart) >= 2)) {
      setScratch(draggedShape(action, imagePoint(local), image));
    } else if ((openShape || lineStart) && points.length) {
      setHover(clampImagePoint(imagePoint(local), image));
    }
  }

  function endGesture(event: PointerEvent<HTMLDivElement>) {
    const action = drag.current;
    drag.current = null;
    setPanning(false);
    if (!image || !action || action.kind === 'pan' || disabled) return;
    const local = localPoint(event);
    const movement = dist(local, action.screenStart);
    if (action.kind === 'draw' && action.shape === 'line' && movement < 3) {
      setPoints([action.start]);
      setHover(null);
      setNotice('');
      setScratch(null);
      return;
    }
    if (movement < 2) {
      setScratch(null);
      return;
    }
    const result = draggedShape(action, imagePoint(local), image);
    const original = action.kind === 'draw' ? undefined : action.annotation;
    if (original ? annotationPoints(original).some((vertex, index) => dist(vertex, result.points[index]) > 1e-6)
      : dist(result.points[0], result.points[1]) * scale >= 3) {
      commit(result.shape, result.points, original);
    }
    setScratch(null);
  }

  function deleteSelection(vertexOnly: boolean) {
    if (!selected || disabled) return;
    if (vertexOnly && selectedVertex !== null &&
      (selected.annotation_type === 'polygon' || selected.annotation_type === 'polyline')) {
      if (commit(selected.annotation_type, annotationPoints(selected).filter((_, index) => index !== selectedVertex), selected)) setSelectedVertex(null);
    } else {
      onAnnotationsChange(annotations.filter(({ id }) => id !== selected.id));
      setSelectedId(null);
      setSelectedVertex(null);
    }
  }

  function addVertex(event: React.MouseEvent<HTMLDivElement>) {
    if (openShape) { finish(); return; }
    if (!selected || disabled || (selected.annotation_type !== 'polygon' && selected.annotation_type !== 'polyline')) return;
    const vertices = annotationPoints(selected);
    const edge = nearestEdgePoint(vertices, imagePoint(localPoint(event)), selected.annotation_type === 'polygon', 9 / scale);
    if (!edge) return;
    vertices.splice(edge.index, 0, edge.point);
    if (commit(selected.annotation_type, vertices, selected)) setSelectedVertex(edge.index);
  }

  const hint = imageError ? 'Could not load this image.' :
    !image ? 'Loading image…' :
    activeTool === 'select' ? 'Drag a shape or its handles to edit it. Double-click a polygon or polyline edge to add a vertex.' :
    activeTool === 'pan' ? 'Drag the image to pan.' : shapeTools[activeTool].help;

  return (
    <div className="mouse-annotation-workspace">
      <div ref={container} tabIndex={0} role="group" aria-label="Annotation image canvas" aria-describedby={helpId}
        data-testid="annotation-stage" data-image-ready={Boolean(image)}
        data-image-x={view.x} data-image-y={view.y} data-image-scale={scale}
        className="mouse-annotation-stage focus-visible:outline focus-visible:outline-2 focus-visible:outline-inset focus-visible:outline-brand-400"
        style={{ cursor: panning ? 'grabbing' : activeTool === 'pan' ? 'grab' : activeTool === 'select' ? 'default' : 'crosshair' }}
        onPointerDown={startGesture}
        onPointerMove={moveGesture}
        onPointerLeave={() => setHover(null)}
        onPointerUp={endGesture}
        onPointerCancel={() => { drag.current = null; setPanning(false); setScratch(null); }}
        onLostPointerCapture={() => {
          if (drag.current) { drag.current = null; setPanning(false); setScratch(null); }
        }}
        onDoubleClick={addVertex}
        onContextMenu={(event) => { if (!disabled && openShape && points.length) { event.preventDefault(); finish(); } }}
        onKeyDown={(event) => {
          if (disabled || event.nativeEvent.isComposing || event.ctrlKey || event.metaKey || event.altKey) return;
          if (event.key === 'Escape') cancel();
          else if (event.key === 'Enter' && openShape && points.length && !event.repeat) finish();
          else if (event.key === 'Backspace' && points.length) { setPoints(points.slice(0, -1)); setNotice(''); }
          else if ((event.key === 'Delete' || event.key === 'Backspace') && selected && !event.repeat) deleteSelection(true);
          else return;
          event.preventDefault();
        }}>
        <Stage ref={stage} width={viewport.width} height={viewport.height} data-testid="konva-stage"
          onWheel={(event) => {
            if (!image) return;
            event.evt.preventDefault();
            if (!drag.current) zoom(event.evt.deltaY < 0 ? 1.12 : 1 / 1.12, localPoint(event.evt));
          }}>
          <Layer>
            <Group x={view.x} y={view.y} scaleX={scale} scaleY={scale}>
              {image && <KonvaImage image={image} listening={false} />}
              <Group clipWidth={image?.width} clipHeight={image?.height}>
                {visibleAnnotations.map((annotation) => <ShapeMark key={annotation.id} annotation={annotation}
                  stroke={stroke(annotation.project_class_id)} scale={scale} selected={annotation.id === (visibleSelection?.id ?? keyboardOverlay?.editingId)} />)}
                {visibleSelection && !disabled && annotationPoints(visibleSelection).map(([x, y], index) => (
                  <Circle key={index} id={String(index)} name="vertex" x={x} y={y} radius={5 / scale}
                    fill={index === selectedVertex ? '#9fbaff' : '#122347'} stroke="#9fbaff" strokeScaleEnabled={false} />
                ))}
                {geometry && scratch && !scratch.id && <ShapeMark annotation={{ ...geometry, annotation_type: scratch.shape }}
                  stroke={stroke(activeClassId)} scale={scale} draft />}
                {scratch?.shape === 'line' && !scratch.id && <DraftVertex point={scratch.points[0]} scale={scale} />}
                {(openShape || lineStart) && points.length > 0 && (
                  <>
                    {points.length > 1 && <VisiblePath points={points.flat()} stroke="#fff8ef" draft />}
                    {hover && <VisiblePath points={[...points[points.length - 1], ...hover]} stroke="#fff8ef" draft dashed />}
                    {openShape === 'polygon' && points.length > 2 &&
                      <VisiblePath points={[...points[points.length - 1], ...points[0]]} stroke="#fff8ef" draft dashed />}
                    {points.map((point, index) => <DraftVertex key={index} point={point} scale={scale} closes={index === 0 && openShape === 'polygon'} />)}
                  </>
                )}
                {keyboardOverlay && (
                  <>
                    {keyboardGeometry ? <ShapeMark annotation={{ ...keyboardGeometry, annotation_type: keyboardOverlay.shape }}
                      stroke="#f0bb7d" scale={scale} draft /> : <Line points={keyboardOverlay.points.flat()} stroke="#f0bb7d"
                        strokeScaleEnabled={false} dash={[5, 4]} listening={false} />}
                    {keyboardOverlay.points.map(([x, y], index) => (
                      <Circle key={index} x={x} y={y} radius={3 / scale} fill="#f0bb7d" listening={false} />
                    ))}
                    <Circle x={keyboardOverlay.cursor[0]} y={keyboardOverlay.cursor[1]} radius={6 / scale}
                      stroke="#f0bb7d" strokeScaleEnabled={false} listening={false} />
                  </>
                )}
              </Group>
            </Group>
          </Layer>
        </Stage>
      </div>
      <div className="mouse-annotation-footer">
        <p id={helpId} className={notice || imageError ? 'text-rose-300' : 'text-slate-300'} aria-live="polite">{notice || hint}</p>
        <div className="mouse-annotation-actions">
          {(openShape || lineStart) && points.length > 0 && <>
            {openShape && <Button type="button" size="sm" disabled={disabled || points.length < shapeTools[openShape].minimum} onClick={finish}>Finish shape</Button>}
            <Button type="button" size="sm" variant="outline" onClick={() => { setPoints(points.slice(0, -1)); setNotice(''); }}>Undo last point</Button>
            <Button type="button" size="sm" variant="ghost" onClick={cancel}>Cancel shape</Button>
          </>}
          {selected && !disabled && <>
            <label className="flex items-center gap-2">Shape class
              <select className="rounded border bg-slate-950 px-2 py-1" value={selected.project_class_id} onChange={(event) => {
                const label = event.target.value;
                onAnnotationsChange(annotations.map((item) => item.id === selected.id ? { ...item, project_class_id: label } : item));
              }}>
                {classes.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
              </select>
            </label>
            {selectedVertex !== null && (selected.annotation_type === 'polygon' || selected.annotation_type === 'polyline') &&
              <Button type="button" size="sm" variant="outline" disabled={annotationPoints(selected).length <= shapeTools[selected.annotation_type].minimum}
                onClick={() => deleteSelection(true)}>Remove vertex</Button>}
            <Button type="button" size="sm" variant="outline" onClick={() => deleteSelection(false)}>Delete shape</Button>
          </>}
        </div>
        <div className="mouse-annotation-zoom">
          <Button type="button" size="sm" variant="outline" aria-label="Zoom out" disabled={!image} onClick={() => zoom(1 / 1.25, [viewport.width / 2, viewport.height / 2])}>−</Button>
          <span className="font-mono" aria-label="Zoom">{Math.round(scale * 100)}%</span>
          <Button type="button" size="sm" variant="outline" aria-label="Zoom in" disabled={!image} onClick={() => zoom(1.25, [viewport.width / 2, viewport.height / 2])}>+</Button>
          <Button type="button" size="sm" variant="ghost" disabled={!image} onClick={fit}>Fit image</Button>
        </div>
      </div>
    </div>
  );
}
