import React, { useState, useEffect, useCallback } from 'react';
import { Stage, Layer, Rect, Circle, Line, Image as KonvaImage } from 'react-konva';
import { ProjectClass } from '@vision-studio/shared-types';

export interface CanvasAnnotation {
  id: string;
  project_class_id: string;
  annotation_type: 'box' | 'polygon';
  coordinates: any;
  bbox: { x: number; y: number; w: number; h: number };
  area: number;
}

interface AnnotationCanvasProps {
  imageUrl: string;
  classes: ProjectClass[];
  activeClassId: string;
  activeTool: 'select' | 'box' | 'polygon';
  annotations: CanvasAnnotation[];
  onAnnotationsChange: (annotations: CanvasAnnotation[]) => void;
  onUndoChange?: (canUndo: boolean, canRedo: boolean) => void;
}

export const AnnotationCanvas: React.FC<AnnotationCanvasProps> = ({
  imageUrl,
  classes,
  activeClassId,
  activeTool,
  annotations,
  onAnnotationsChange,
  onUndoChange,
}) => {
  const [imageObj, setImageObj] = useState<HTMLImageElement | null>(null);
  const [scale, setScale] = useState<number>(1);
  const [position, setPosition] = useState<{ x: number; y: number }>({ x: 0, y: 0 });

  // Drawing state
  const [isDrawingBox, setIsDrawingBox] = useState(false);
  const [boxStart, setBoxStart] = useState<{ x: number; y: number } | null>(null);
  const [currentBox, setCurrentBox] = useState<{ x: number; y: number; w: number; h: number } | null>(null);

  // Polygon state
  const [polyPoints, setPolyPoints] = useState<number[]>([]);

  // Selection
  const [selectedId, setSelectedId] = useState<string | null>(null);

  // Undo/Redo history stack
  const [history, setHistory] = useState<CanvasAnnotation[][]>([annotations]);
  const [historyIndex, setHistoryIndex] = useState<number>(0);

  // Load Image
  useEffect(() => {
    const img = new Image();
    img.src = imageUrl;
    img.crossOrigin = 'Anonymous';
    img.onload = () => setImageObj(img);
  }, [imageUrl]);

  // Push new history state
  const pushHistory = useCallback(
    (newAnns: CanvasAnnotation[]) => {
      const nextHistory = history.slice(0, historyIndex + 1);
      nextHistory.push(newAnns);
      if (nextHistory.length > 25) nextHistory.shift();
      setHistory(nextHistory);
      setHistoryIndex(nextHistory.length - 1);
      onAnnotationsChange(newAnns);
    },
    [history, historyIndex, onAnnotationsChange]
  );

  // Sync external undo status
  useEffect(() => {
    onUndoChange?.(historyIndex > 0, historyIndex < history.length - 1);
  }, [historyIndex, history.length, onUndoChange]);

  const handleUndo = useCallback(() => {
    if (historyIndex > 0) {
      const prev = history[historyIndex - 1];
      setHistoryIndex(historyIndex - 1);
      onAnnotationsChange(prev);
    }
  }, [historyIndex, history, onAnnotationsChange]);

  const handleRedo = useCallback(() => {
    if (historyIndex < history.length - 1) {
      const next = history[historyIndex + 1];
      setHistoryIndex(historyIndex + 1);
      onAnnotationsChange(next);
    }
  }, [historyIndex, history, onAnnotationsChange]);

  // Keyboard events (Del, Ctrl+Z, Ctrl+Y)
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') {
        if (e.shiftKey) {
          handleRedo();
        } else {
          handleUndo();
        }
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'y') {
        handleRedo();
      } else if (e.key === 'Delete' || e.key === 'Backspace') {
        if (selectedId) {
          const filtered = annotations.filter((a) => a.id !== selectedId);
          setSelectedId(null);
          pushHistory(filtered);
        }
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [selectedId, annotations, handleUndo, handleRedo, pushHistory]);

  const getClassColor = (classId: string) => {
    const cls = classes.find((c) => c.id === classId);
    return cls?.color || '#3B82F6';
  };

  // Mouse wheel zoom
  const handleWheel = (e: any) => {
    e.evt.preventDefault();
    const scaleBy = 1.05;
    const stage = e.target.getStage();
    const oldScale = stage.scaleX();

    const pointer = stage.getPointerPosition();
    const mousePointTo = {
      x: (pointer.x - stage.x()) / oldScale,
      y: (pointer.y - stage.y()) / oldScale,
    };

    const newScale = e.evt.deltaY < 0 ? oldScale * scaleBy : oldScale / scaleBy;
    setScale(newScale);
    setPosition({
      x: pointer.x - mousePointTo.x * newScale,
      y: pointer.y - mousePointTo.y * newScale,
    });
  };

  // Mouse Handlers for Box & Polygon Drawing
  const handleMouseDown = (e: any) => {
    if (activeTool === 'select') {
      const clickedOnEmpty = e.target === e.target.getStage() || e.target.name() === 'background-img';
      if (clickedOnEmpty) {
        setSelectedId(null);
      }
      return;
    }

    const stage = e.target.getStage();
    const point = stage.getRelativePointerPosition();

    if (activeTool === 'box') {
      setIsDrawingBox(true);
      setBoxStart(point);
      setCurrentBox({ x: point.x, y: point.y, w: 0, h: 0 });
    } else if (activeTool === 'polygon') {
      // Check if near first vertex to close loop
      if (polyPoints.length >= 6) {
        const firstX = polyPoints[0];
        const firstY = polyPoints[1];
        const dist = Math.hypot(point.x - firstX, point.y - firstY);
        if (dist < 15) {
          // Close loop!
          const ptsPairs: number[][] = [];
          for (let i = 0; i < polyPoints.length; i += 2) {
            ptsPairs.push([polyPoints[i], polyPoints[i + 1]]);
          }

          // Calculate bounding box
          const xs = ptsPairs.map((p) => p[0]);
          const ys = ptsPairs.map((p) => p[1]);
          const minX = Math.min(...xs);
          const maxX = Math.max(...xs);
          const minY = Math.min(...ys);
          const maxY = Math.max(...ys);

          const newAnn: CanvasAnnotation = {
            id: `poly-${Date.now()}`,
            project_class_id: activeClassId,
            annotation_type: 'polygon',
            coordinates: { points: ptsPairs },
            bbox: { x: minX, y: minY, w: maxX - minX, h: maxY - minY },
            area: (maxX - minX) * (maxY - minY) * 0.5,
          };

          setPolyPoints([]);
          pushHistory([...annotations, newAnn]);
          return;
        }
      }

      setPolyPoints([...polyPoints, point.x, point.y]);
    }
  };

  const handleMouseMove = (e: any) => {
    if (!isDrawingBox || !boxStart) return;
    const stage = e.target.getStage();
    const point = stage.getRelativePointerPosition();

    const x = Math.min(boxStart.x, point.x);
    const y = Math.min(boxStart.y, point.y);
    const w = Math.abs(point.x - boxStart.x);
    const h = Math.abs(point.y - boxStart.y);

    setCurrentBox({ x, y, w, h });
  };

  const handleMouseUp = () => {
    if (isDrawingBox && currentBox && currentBox.w > 5 && currentBox.h > 5) {
      const newAnn: CanvasAnnotation = {
        id: `box-${Date.now()}`,
        project_class_id: activeClassId,
        annotation_type: 'box',
        coordinates: currentBox,
        bbox: currentBox,
        area: currentBox.w * currentBox.h,
      };

      pushHistory([...annotations, newAnn]);
    }
    setIsDrawingBox(false);
    setBoxStart(null);
    setCurrentBox(null);
  };

  return (
    <div className="relative w-full h-full bg-slate-950 overflow-hidden flex items-center justify-center">
      <Stage
        width={1000}
        height={700}
        scaleX={scale}
        scaleY={scale}
        x={position.x}
        y={position.y}
        onWheel={handleWheel}
        onMouseDown={handleMouseDown}
        onMouseMove={handleMouseMove}
        onMouseUp={handleMouseUp}
        data-testid="konva-stage"
      >
        <Layer>
          {imageObj && <KonvaImage image={imageObj} name="background-img" />}

          {/* Render Existing Annotations */}
          {annotations.map((ann) => {
            const color = getClassColor(ann.project_class_id);
            const isSelected = ann.id === selectedId;

            if (ann.annotation_type === 'box') {
              return (
                <Rect
                  key={ann.id}
                  id={ann.id}
                  x={ann.bbox.x}
                  y={ann.bbox.y}
                  width={ann.bbox.w}
                  height={ann.bbox.h}
                  stroke={color}
                  strokeWidth={isSelected ? 3 : 2}
                  fill={`${color}33`}
                  draggable={activeTool === 'select'}
                  onClick={() => setSelectedId(ann.id)}
                  onTap={() => setSelectedId(ann.id)}
                />
              );
            } else if (ann.annotation_type === 'polygon' && ann.coordinates?.points) {
              const flatPoints = ann.coordinates.points.flat();
              return (
                <Line
                  key={ann.id}
                  id={ann.id}
                  points={flatPoints}
                  stroke={color}
                  strokeWidth={isSelected ? 3 : 2}
                  fill={`${color}33`}
                  closed={true}
                  onClick={() => setSelectedId(ann.id)}
                />
              );
            }
            return null;
          })}

          {/* Drawing Box Preview */}
          {currentBox && (
            <Rect
              x={currentBox.x}
              y={currentBox.y}
              width={currentBox.w}
              height={currentBox.h}
              stroke={getClassColor(activeClassId)}
              strokeWidth={2}
              dash={[4, 4]}
            />
          )}

          {/* Drawing Polygon Preview */}
          {polyPoints.length > 0 && (
            <>
              <Line
                points={polyPoints}
                stroke={getClassColor(activeClassId)}
                strokeWidth={2}
                dash={[4, 4]}
              />
              {polyPoints.map((val, idx) => {
                if (idx % 2 === 0) {
                  return (
                    <Circle
                      key={idx}
                      x={val}
                      y={polyPoints[idx + 1]}
                      radius={idx === 0 ? 6 : 4}
                      fill={idx === 0 ? '#10B981' : getClassColor(activeClassId)}
                    />
                  );
                }
                return null;
              })}
            </>
          )}
        </Layer>
      </Stage>
    </div>
  );
};
