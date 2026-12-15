import React, { useState, useEffect, useRef } from 'react';
import { Project, MediaAsset } from '@vision-studio/shared-types';
import { downloadLabelMeAnnotations, fetchProjectMedia, uploadProjectMedia, fetchMediaAnnotations, saveMediaAnnotations, getMediaFileUrl, getMediaThumbnailUrl, saveCaptureGroup, AnnotationConflictError, type AnnotationSnapshot } from '@/features/media/api/mediaApi';
import { getProject } from '@/features/projects/api/projectsApi';
import { AnnotationCanvas, type AnnotationTool } from '@/features/labeling/components/AnnotationCanvas';
import { AutoLabelPanel } from '@/features/labeling/components/AutoLabelPanel';
import { KeyboardAnnotationPanel, type KeyboardOverlay } from '@/features/labeling/components/KeyboardAnnotationPanel';
import { annotationInputs, recordAnnotations, startAnnotationHistory, stepAnnotationHistory, type AnnotationHistory } from '@/features/labeling/components/annotationHistory';
import { readAnnotationDraft, writeAnnotationDraft } from '@/features/labeling/components/annotationDraft';
import { shapeTools, type CanvasAnnotation } from '@/features/labeling/components/annotationGeometry';
import { LabelingCommands } from '@/features/labeling/components/LabelingCommands';
import { defaultLabelingShortcuts, labelingChord, labelingCommandNames, readLabelingShortcuts, type LabelingCommand, type LabelingShortcuts } from '@/features/labeling/components/labelingShortcuts';
import { ReviewQueuePanel } from '@/features/labeling/components/ReviewQueuePanel';
import { ClassSelector } from '@/features/labeling/components/ClassSelector';
import { DatasetImportDialog } from '@/features/media/components/DatasetImportDialog';
import { CocoImportDialog } from '@/features/datasets/components/CocoImportDialog';
import { ExportDatasetModal } from '@/features/labeling/components/ExportDatasetModal';
import { QualityLinterModal } from '@/features/labeling/components/QualityLinterModal';
import { CameraManagerModal } from '@/features/labeling/components/CameraManagerModal';
import { SemanticSearchModal } from '@/features/inference/components/SemanticSearchModal';
import { autoLabelApply, autoLabelPreview, predictSam, previewExternalAnnotations, type AnnotationImportPreview } from '@/services/studioApi';
import { AnnotationImportDialog } from '@/features/labeling/components/AnnotationImportDialog';
import { Button } from '@/shared/components/ui/button';
import {
  Square,
  Pentagon,
  Circle,
  Dot,
  Minus,
  Spline,
  Hand,
  MousePointer,
  Save,
  Upload,
  Download,
  Image as ImageIcon,
  ArrowLeft,
  ArrowRight,
  Keyboard,
  ClipboardCheck,
  Command,
  Undo2,
  Redo2,
  ShieldAlert,
  FileCode,
  ScanLine,
  Video,
  Search,
} from 'lucide-react';

interface LabelingStudioViewProps {
  project: Project;
  onBackToDashboard: () => void;
  onProjectChange: (project: Project) => void;
  initialMediaId?: string;
  initialAnnotationId?: string;
}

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

export const LabelingStudioView: React.FC<LabelingStudioViewProps> = ({
  project,
  onBackToDashboard,
  onProjectChange,
  initialMediaId,
  initialAnnotationId,
}) => {
  const [mediaAssets, setMediaAssets] = useState<MediaAsset[]>([]);
  const [activeMediaId, setActiveMediaId] = useState(initialMediaId ?? '');
  const [isLoadingMedia, setIsLoadingMedia] = useState(true);
  const [activeTool, setActiveTool] = useState<AnnotationTool>('box');
  const [activeClassId, setActiveClassId] = useState(project.classes[0]?.id || '');
  const [histories, setHistories] = useState<Record<string, AnnotationHistory>>({});
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState('');
  const [loadError, setLoadError] = useState('');
  const [mediaError, setMediaError] = useState('');
  const [uploadError, setUploadError] = useState('');
  const [operationError, setOperationError] = useState('');
  const [conflicts, setConflicts] = useState<Record<string, boolean>>({});
  const [draftErrors, setDraftErrors] = useState<Record<string, boolean>>({});
  const [pendingDrafts, setPendingDrafts] = useState(0);
  const [keyboardEnabled, setKeyboardEnabled] = useState(!!initialAnnotationId);
  const [requestedLabel, setRequestedLabel] = useState({ mediaId: initialMediaId, annotationId: initialAnnotationId });
  const [captureGroup, setCaptureGroup] = useState('');
  const [reviewOpen, setReviewOpen] = useState(false);
  const [commandsOpen, setCommandsOpen] = useState(false);
  const [shortcuts, setShortcuts] = useState<LabelingShortcuts>({ ...defaultLabelingShortcuts });
  const commandsButton = useRef<HTMLButtonElement>(null);
  const commandsOpener = useRef<HTMLElement | null>(null);
  const [overlay, setOverlay] = useState<KeyboardOverlay | null>(null);
  const [keyboardDraft, setKeyboardDraft] = useState(false);
  const [mouseDraft, setMouseDraft] = useState(false);
  const geometryDraft = keyboardDraft || mouseDraft;
  const [reload, setReload] = useState(0);

  const [isExportModalOpen, setIsExportModalOpen] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [cocoImportOpen, setCocoImportOpen] = useState(false);
  const [isLinterModalOpen, setIsLinterModalOpen] = useState(false);
  const [isCameraModalOpen, setIsCameraModalOpen] = useState(false);
  const [isSearchModalOpen, setIsSearchModalOpen] = useState(false);
  const [annotationImport, setAnnotationImport] = useState<{
    file: File;
    preview: AnnotationImportPreview;
  }>();
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const annotationFileInputRef = useRef<HTMLInputElement | null>(null);

  const activeMediaIndex = mediaAssets.findIndex((asset) => asset.id === activeMediaId);
  const activeMedia = mediaAssets[activeMediaIndex];
  const history = histories[activeMediaId];
  const annotations = history?.entries[history.current] ?? [];
  const dirty = !!history?.current;
  const conflict = !!conflicts[activeMediaId];
  const canNavigate = !busy && !geometryDraft;
  const canEdit = !!history && !busy;
  const canSave = canEdit && !geometryDraft && !conflict;
  const bounds = activeMedia?.width && activeMedia.height ? { width: activeMedia.width, height: activeMedia.height } : null;

  useEffect(() => {
    setCaptureGroup(activeMedia?.capture_group ?? '');
  }, [activeMedia?.id, activeMedia?.capture_group]);

  const setSnapshot = (id: string, snapshot: AnnotationSnapshot) =>
    setHistories((all) => ({ ...all, [id]: startAnnotationHistory(snapshot) }));

  const loadMedia = async () => {
    setIsLoadingMedia(true);
    setMediaError('');
    try {
      const data = await fetchProjectMedia(project.id);
      setMediaAssets(data);
      if (initialMediaId && !data.some((asset) => asset.id === initialMediaId)) {
        setStatus('That snapshot image is no longer in this project.');
      }
      setActiveMediaId((id) => data.some((media) => media.id === id) ? id : data[0]?.id ?? '');
    } catch (error) {
      setMediaError(error instanceof Error ? error.message : 'Could not load the project images.');
    } finally {
      setIsLoadingMedia(false);
    }
  };

  useEffect(() => { void loadMedia(); }, [project.id]);

  useEffect(() => {
    if (!activeMediaId || history) return;
    let cancelled = false;
    setLoadError('');
    fetchMediaAnnotations(activeMediaId).then(async (snapshot) => {
      const draft = await readAnnotationDraft(activeMediaId).catch(() => {
        if (!cancelled) setStatus('Could not read the local annotation draft.');
        return null;
      });
      if (cancelled) return;
      if (!draft) {
        setSnapshot(activeMediaId, snapshot);
        return;
      }
      setHistories((all) => ({
        ...all, [activeMediaId]: recordAnnotations(startAnnotationHistory(draft.base), draft.annotations),
      }));
      setConflicts((all) => ({ ...all, [activeMediaId]: draft.base.revision !== snapshot.revision }));
      setStatus('Recovered your annotation draft.');
    }).catch((error: unknown) => {
      if (!cancelled) setLoadError(error instanceof Error ? error.message : 'Could not load annotations for this image.');
    });
    return () => { cancelled = true; };
  }, [activeMediaId, history, reload]);

  useEffect(() => {
    let cancelled = false;
    void readLabelingShortcuts().then((saved) => {
      if (!cancelled) setShortcuts(saved);
    }).catch(() => {
      if (!cancelled) setStatus('Could not read saved shortcuts. Default shortcuts are active.');
    });
    return () => { cancelled = true; };
  }, []);

  const hasUnprotectedWork = geometryDraft || pendingDrafts > 0 || Object.values(draftErrors).some(Boolean);
  useEffect(() => {
    if (!hasUnprotectedWork) return;
    const preventClose = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', preventClose);
    return () => window.removeEventListener('beforeunload', preventClose);
  }, [hasUnprotectedWork]);

  const backupDraft = async (id: string, draft: AnnotationHistory | null) => {
    setPendingDrafts((count) => count + 1);
    try {
      await writeAnnotationDraft(id, draft);
      setDraftErrors((all) => ({ ...all, [id]: false }));
    } catch {
      setDraftErrors((all) => ({ ...all, [id]: true }));
    } finally {
      setPendingDrafts((count) => count - 1);
    }
  };

  const updateDraft = (id: string, draft: AnnotationHistory) => {
    setHistories((all) => ({ ...all, [id]: draft }));
    void backupDraft(id, draft);
  };

  const record = (next: CanvasAnnotation[]) => {
    if (history) updateDraft(activeMediaId, recordAnnotations(history, next));
  };

  const stepHistory = (direction: -1 | 1) => {
    if (!history || !canEdit || geometryDraft) return;
    updateDraft(activeMediaId, stepAnnotationHistory(history, direction));
  };

  const selectMedia = (id: string) => {
    if (!canNavigate || id === activeMediaId) return;
    setStatus('');
    setLoadError('');
    setOperationError('');
    setActiveMediaId(id);
  };

  const nextMedia = mediaAssets[activeMediaIndex + 1];
  const previousMedia = mediaAssets[activeMediaIndex - 1];

  const handleBulkUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files;
    if (!files?.length) return;
    setUploadError('');
    try {
      const result = await uploadProjectMedia(project.id, files);
      if (result.skipped_count) {
        const examples = result.skipped_files.slice(0, 3).map(({ filename, reason }) => `${filename} · ${reason}`);
        setUploadError(`Uploaded ${result.uploaded_count} of ${files.length} images. ${examples.join(' ')}`);
      }
      if (result.uploaded_count) await loadMedia();
    } catch (error) {
      setUploadError(error instanceof Error ? error.message : 'Could not upload those images.');
    } finally {
      e.target.value = '';
    }
  };

  const runAnnotationOperation = async (operation: () => Promise<void>) => {
    setBusy(true);
    setStatus('');
    setOperationError('');
    try {
      await operation();
    } catch (err) {
      if (err instanceof AnnotationConflictError) {
        setConflicts((all) => ({ ...all, [activeMediaId]: true }));
      } else {
        setOperationError(err instanceof Error ? err.message : 'The annotation operation failed.');
      }
    } finally {
      setBusy(false);
    }
  };

  const handleRunSamWand = () => runAnnotationOperation(async () => {
    if (!bounds || !canEdit) return;
    const res = await predictSam(activeMediaId, [[bounds.width / 2, bounds.height / 2]], [1]);
    if (!res.polygons?.[0]?.length) {
      setStatus('SAM found no polygons.');
      return;
    }
    record([...annotations, {
      id: crypto.randomUUID(), project_class_id: activeClassId, annotation_type: 'polygon',
      coordinates: { points: res.polygons[0].map(([x, y]) => [x, y]) },
      bbox: res.bbox, area: res.area, is_model_generated: true,
    }]);
    const provenance = res.adapter === 'grabcut-fallback'
      ? 'GrabCut fallback draft — no SAM checkpoint configured'
      : `${res.model_id} proposal`;
    setStatus(`${provenance} added a polygon to the draft.`);
  });

  const handleImportAnnotationFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file || !canSave || dirty) return;
    await runAnnotationOperation(async () => {
      const preview = await previewExternalAnnotations(project.id, activeMediaId, file);
      setAnnotationImport({ file, preview });
    });
  };

  const handleAutoLabel = (confidence: number, persist: boolean) => runAnnotationOperation(async () => {
    if (persist) {
      await autoLabelApply(activeMediaId, confidence, activeClassId);
      setSnapshot(activeMediaId, await fetchMediaAnnotations(activeMediaId));
      setStatus('Model suggestions saved.');
      return;
    }
    const suggestions = await autoLabelPreview(activeMediaId, confidence, activeClassId);
    if (suggestions.length) record([...annotations, ...suggestions.map((ann) => ({
      ...ann, id: crypto.randomUUID(), is_model_generated: true,
    }))]);
    setStatus(`${suggestions.length} suggestions added to the draft.`);
  });

  const handleSaveAnnotations = async (advance = false) => {
    if (!canSave || !history) return;
    await runAnnotationOperation(async () => {
      const saved = await saveMediaAnnotations(activeMediaId, annotationInputs(history), history.base.revision);
      setSnapshot(activeMediaId, saved);
      await backupDraft(activeMediaId, null);
      setMediaAssets((prev) => prev.map((media) => media.id === activeMediaId
        ? { ...media, annotation_status: saved.annotations.length ? 'completed' : 'unannotated' }
        : media));
      if (advance && nextMedia) selectMedia(nextMedia.id);
      setStatus('Annotations saved.');
    });
  };

  const reloadSavedAnnotations = () => runAnnotationOperation(async () => {
    setSnapshot(activeMediaId, await fetchMediaAnnotations(activeMediaId));
    await backupDraft(activeMediaId, null);
    setConflicts((all) => ({ ...all, [activeMediaId]: false }));
    setStatus('Loaded the saved annotations.');
  });

  const toggleKeyboard = () => { setKeyboardEnabled((enabled) => !enabled); setReviewOpen(false); };
  const toggleReview = () => { setReviewOpen((open) => !open); setKeyboardEnabled(false); };
  const openCommands = (opener: HTMLElement) => {
    commandsOpener.current = opener;
    setCommandsOpen(true);
  };
  const command = (id: LabelingCommand, enabled: boolean, run: () => void) => ({
    id, label: labelingCommandNames[id], enabled, run,
  });
  const commands = [
    command('save', canSave, () => void handleSaveAnnotations()),
    command('saveNext', canSave && !!nextMedia, () => void handleSaveAnnotations(true)),
    command('undo', canEdit && !geometryDraft && !!history?.current, () => stepHistory(-1)),
    command('redo', canEdit && !geometryDraft && !!history && history.current < history.entries.length - 1, () => stepHistory(1)),
    command('previous', canNavigate && !!previousMedia, () => selectMedia(previousMedia.id)),
    command('next', canNavigate && !!nextMedia, () => selectMedia(nextMedia.id)),
    { label: keyboardEnabled ? 'Hide keyboard labeling' : 'Show keyboard labeling', enabled: !!bounds && canEdit && !geometryDraft, run: toggleKeyboard },
    { label: reviewOpen ? 'Hide review queue' : 'Show review queue', enabled: !!activeMedia && !busy && !geometryDraft, run: toggleReview },
    { label: 'Import images', enabled: !busy, run: () => fileInputRef.current?.click() },
    { label: 'Export dataset', enabled: !busy, run: () => setIsExportModalOpen(true) },
  ];

  return (
    <div className="labeling-workspace"
      onKeyDown={(event) => {
        const target = event.target as HTMLElement;
        if (event.defaultPrevented || event.repeat || commandsOpen ||
          target.closest('input, textarea, select, [contenteditable], [role="dialog"]') ||
          isExportModalOpen || isLinterModalOpen || isCameraModalOpen || isSearchModalOpen || cocoImportOpen) return;
        const chord = labelingChord(event.nativeEvent);
        if (!chord) return;
        if (chord === shortcuts.commands) {
          event.preventDefault();
          openCommands(target);
          return;
        }
        const action = commands.find((item) => 'id' in item && item.id && shortcuts[item.id] === chord)
          ?? (chord === 'mod+y' && shortcuts.redo === defaultLabelingShortcuts.redo ? commands.find((item) => 'id' in item && item.id === 'redo') : undefined);
        if (action) {
          event.preventDefault();
          if (action.enabled) action.run();
        }
      }}>
      {/* Hidden File Input for Image Import */}
      <input
        type="file"
        ref={fileInputRef}
        onChange={handleBulkUpload}
        multiple
        accept="image/jpeg,image/png,image/webp,image/bmp"
        className="hidden"
        data-testid="input-media-upload"
      />

      {/* Hidden File Input for Annotation Import (Pascal VOC XML, CVAT XML, LabelMe JSON) */}
      <input
        type="file"
        ref={annotationFileInputRef}
        onChange={handleImportAnnotationFile}
        accept=".xml,.json,.txt"
        className="hidden"
        data-testid="input-annotation-import"
      />

      {/* Left Media Thumbnail Sidebar */}
      <aside className="labeling-library" aria-label="Image library">
          <div className="labeling-library-header">
            <Button
              variant="ghost"
              size="sm"
              disabled={busy}
              onClick={() => {
                if (!hasUnprotectedWork || window.confirm('Some changes have no local backup. Leave the labeling studio?')) {
                  onBackToDashboard();
                }
              }}
              className="text-xs text-slate-400 hover:text-slate-200"
            >
              <ArrowLeft size={15} aria-hidden="true" /> Projects
            </Button>
            <span className="font-mono text-xs text-slate-400">{mediaAssets.length} {mediaAssets.length === 1 ? 'image' : 'images'}</span>
          </div>

          <div className="p-3">
            <Button
              data-testid="btn-upload-images"
              size="sm"
              variant={mediaAssets.length ? 'outline' : 'default'}
              onClick={() => fileInputRef.current?.click()}
              className="w-full"
            >
              <Upload size={15} aria-hidden="true" /> Upload images
            </Button>
          </div>

          <div className="px-3 pb-3">
            <Button size="sm" variant="outline" className="w-full" onClick={() => setImportOpen(true)}>Import folder or ZIP</Button>
            <Button size="sm" variant="outline" className="mt-2 w-full" disabled={dirty || geometryDraft || busy} onClick={() => setCocoImportOpen(true)}>Import COCO annotations</Button>
          </div>

          {/* Media Grid List */}
          <div className="labeling-images">
            {isLoadingMedia ? (
              <div className="text-center py-6 text-xs text-slate-500">Loading assets...</div>
            ) : (
              mediaAssets.map((media, idx) => {
                const isActive = idx === activeMediaIndex;
                return (
                  <button
                    type="button"
                    key={media.id}
                    aria-current={isActive ? 'true' : undefined}
                    disabled={!canNavigate}
                    onClick={() => selectMedia(media.id)}
                    data-testid={`media-thumb-${media.id}`}
                    className="labeling-image-row"
                  >
                    <div className="w-10 h-10 rounded bg-slate-800 flex items-center justify-center overflow-hidden shrink-0 border border-slate-700/50">
                      {media.thumbnail_path ? (
                        <img
                          src={getMediaThumbnailUrl(media.id)}
                          alt=""
                          className="w-full h-full object-cover"
                          onError={(e) => {
                            (e.target as HTMLImageElement).style.display = 'none';
                          }}
                        />
                      ) : (
                        <ImageIcon className="h-5 w-5 text-slate-500" />
                      )}
                    </div>

                    <div className="min-w-0 flex-1">
                      <div className="text-xs font-medium text-slate-200 truncate">{media.filename}</div>
                      <div className="mt-1 text-[11px] text-slate-400">
                        {histories[media.id]?.current ? (
                          <span className="text-brand-300">Unsaved</span>
                        ) : media.annotation_status === 'completed' ? (
                          <span className="text-emerald-400">Labeled</span>
                        ) : (
                          <span>Unlabeled</span>
                        )}
                      </div>
                    </div>
                  </button>
                );
              })
            )}
          </div>
      </aside>

      {/* Main Studio Area */}
      <div className="labeling-editor">
        {/* Top Control Bar */}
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
              classes={project.classes}
              activeClassId={activeClassId}
              onSelectClass={(id) => setActiveClassId(id)}
            />
          </div>

          <div className="labeling-toolbar-actions">
            <Button
              variant="outline"
              size="sm"
              onClick={handleRunSamWand}
              disabled={!canEdit || !bounds || !activeClassId || geometryDraft}
              title="SAM 2: Auto-Segment foreground object at center"
            >
              <ScanLine className="h-3.5 w-3.5 mr-1" />
              SAM 2 segment
            </Button>

            <Button
              variant="outline"
              size="sm"
              onClick={() => setIsCameraModalOpen(true)}
              title="Connect RTSP / IP Camera and grab frames"
            >
              <Video className="h-3.5 w-3.5" /> RTSP cameras
            </Button>

            <Button
              variant="outline"
              size="sm"
              onClick={() => setIsSearchModalOpen(true)}
              title="Local Semantic Image Search & Clustering (F20)"
            >
              <Search className="h-3.5 w-3.5" /> Semantic search
            </Button>

            <Button
              variant="outline"
              size="sm"
              onClick={() => setIsLinterModalOpen(true)}
              title="Audit dataset annotations for bugs and noise"
            >
              <ShieldAlert className="h-3.5 w-3.5" /> Quality linter
            </Button>

            <Button
              variant="outline"
              size="sm"
              onClick={() => annotationFileInputRef.current?.click()}
              disabled={!canSave || dirty}
              className="border-slate-700 text-slate-300 hover:bg-slate-800 text-xs"
              title="Import LabelMe JSON, Pascal VOC, or CVAT XML"
            >
              <FileCode className="h-3.5 w-3.5 mr-1" /> Import labels
            </Button>
            <Button variant="outline" size="sm" disabled={!activeMedia || !canSave || dirty || !annotations.length}
              title="Download saved annotations for this image"
              onClick={() => void runAnnotationOperation(() => downloadLabelMeAnnotations(activeMediaId, activeMedia.filename))}>
              <Download size={14} aria-hidden="true" /> LabelMe JSON
            </Button>

            <AutoLabelPanel disabled={!canEdit || geometryDraft} canApply={canSave && !dirty} onRequest={handleAutoLabel} />
            <Button
              data-testid="btn-save-annotations"
              size="sm"
              onClick={() => void handleSaveAnnotations()}
              disabled={!canSave}
            >
              <Save className="h-3.5 w-3.5 mr-1.5" /> Save Annotations
            </Button>

            <Button
              data-testid="btn-open-export"
              size="sm"
              variant="outline"
              onClick={() => setIsExportModalOpen(true)}
            >
              <Download className="h-3.5 w-3.5 mr-1.5" /> Export Dataset
            </Button>
          </div>
        </div>

        {activeMedia && (
          <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-slate-800 bg-slate-900/80 px-4 py-2">
            <Button ref={commandsButton} type="button" variant="outline" size="sm"
              onClick={(event) => openCommands(event.currentTarget)}>
              <Command className="mr-1.5 h-4 w-4" /> Commands
            </Button>
            <Button type="button" variant="outline" size="sm" disabled={!bounds || !canEdit || geometryDraft}
              aria-pressed={keyboardEnabled} onClick={toggleKeyboard}>
              <Keyboard className="mr-1.5 h-4 w-4" /> Keyboard labeling
            </Button>
            <Button type="button" variant="outline" size="sm" disabled={geometryDraft || busy}
              aria-pressed={reviewOpen} onClick={toggleReview}>
              <ClipboardCheck className="mr-1.5 h-4 w-4" /> Review queue
            </Button>
            <Button type="button" variant="ghost" size="sm" disabled={!canEdit || geometryDraft || !history?.current}
              onClick={() => stepHistory(-1)}><Undo2 className="mr-1 h-4 w-4" /> Undo</Button>
            <Button type="button" variant="ghost" size="sm" disabled={!canEdit || geometryDraft || !history || history.current === history.entries.length - 1}
              onClick={() => stepHistory(1)}><Redo2 className="mr-1 h-4 w-4" /> Redo</Button>
            <span className="min-w-24 grow text-xs text-slate-300" role="status">
              {busy ? 'Working…' : status || (geometryDraft ? 'Finish or cancel the shape to continue.' : dirty ? 'Unsaved annotations' : '')}
            </span>
            <span className="text-xs tabular-nums text-slate-400">{activeMediaIndex + 1} / {mediaAssets.length}</span>
            <Button type="button" variant="ghost" size="sm" disabled={!canNavigate || !previousMedia}
              onClick={() => selectMedia(previousMedia.id)}><ArrowLeft className="mr-1 h-4 w-4" /> Previous image</Button>
            <Button type="button" variant="ghost" size="sm" disabled={!canNavigate || !nextMedia}
              onClick={() => selectMedia(nextMedia.id)}>Next image <ArrowRight className="ml-1 h-4 w-4" /></Button>
            <Button type="button" variant="outline" size="sm" disabled={!canSave || !nextMedia}
              onClick={() => void handleSaveAnnotations(true)}>Save and next</Button>
          </div>
        )}

        {mediaError && (
          <div role="alert" className="flex items-center justify-between gap-3 px-4 py-2 text-xs text-rose-300">
            <p>{mediaError}</p>
            <Button variant="outline" size="sm" onClick={() => void loadMedia()}>Retry loading images</Button>
          </div>
        )}
        {uploadError && (
          <div role="alert" className="flex items-center justify-between gap-3 px-4 py-2 text-xs text-amber-200">
            <p>{uploadError}</p>
            <Button variant="ghost" size="sm" onClick={() => setUploadError('')}>Dismiss upload notice</Button>
          </div>
        )}
        {operationError && <p role="alert" className="px-4 py-2 text-xs text-rose-300">{operationError}</p>}
        {conflict && (
          <div role="alert" className="flex items-center justify-between gap-3 border-b border-amber-500/30 bg-amber-950/30 px-4 py-2 text-xs text-amber-200">
            <p>Another save changed this image. Your draft is still open.</p>
            <Button variant="outline" size="sm" disabled={busy || geometryDraft} onClick={reloadSavedAnnotations}>Discard draft and reload</Button>
          </div>
        )}
        {activeMedia && (
          <details className="border-y border-slate-800 px-4 py-2 text-xs text-slate-300">
            <summary className="w-fit cursor-pointer select-none">
              Capture group{activeMedia.capture_group ? ` · ${activeMedia.capture_group}` : ''}
            </summary>
            <form className="mt-2 flex flex-wrap items-end gap-2" onSubmit={(event) => {
              event.preventDefault();
              void runAnnotationOperation(async () => {
                const updated = await saveCaptureGroup(activeMedia.id, captureGroup.trim());
                setMediaAssets((current) => current.map((image) => image.id === updated.id ? updated : image));
                setStatus('Capture group saved.');
              });
            }}>
              <label className="block">Capture sequence
                <input className="ml-2 rounded border border-slate-700 bg-slate-950 p-1.5" value={captureGroup} maxLength={100}
                  onChange={(event) => setCaptureGroup(event.target.value)} disabled={!canNavigate} />
              </label>
              <Button size="sm" variant="outline" type="submit" disabled={!canNavigate || captureGroup.trim() === (activeMedia.capture_group ?? '')}>Save capture group</Button>
              <span className="text-slate-400">Images in the same group stay in one split.</span>
            </form>
          </details>
        )}
        {draftErrors[activeMediaId] && (
          <div role="alert" className="flex items-center justify-between gap-3 border-b border-amber-500/30 bg-amber-950/30 px-4 py-2 text-xs text-amber-200">
            <p>Could not update the local annotation backup.</p>
            <Button variant="outline" size="sm" disabled={busy} onClick={() => void backupDraft(activeMediaId, history ?? null)}>Retry draft backup</Button>
          </div>
        )}
        {loadError && (
          <div role="alert" className="flex items-center justify-between gap-3 border-b border-amber-500/30 px-4 py-2 text-xs text-amber-200">
            <p>{loadError}</p>
            <Button variant="outline" size="sm" onClick={() => { setLoadError(''); setReload((count) => count + 1); }}>Retry loading annotations</Button>
          </div>
        )}

        <div className="labeling-canvas-area">
          {activeMedia ? (
            <>
              <div className="labeling-image-stage">
                <div className="labeling-image-info">
                  <span title={activeMedia.filename}>{activeMedia.filename}</span>
                  {bounds && <span>{bounds.width} × {bounds.height} px</span>}
                </div>
                <div className="labeling-stage-content"><AnnotationCanvas
                  key={activeMedia.id}
                  imageUrl={getMediaFileUrl(activeMedia.id)}
                  classes={project.classes}
                  activeClassId={activeClassId}
                  activeTool={activeTool}
                  annotations={annotations}
                  onAnnotationsChange={record}
                  keyboardOverlay={keyboardEnabled ? overlay : null}
                  onPointerDraftChange={setMouseDraft}
                  disabled={!canEdit || keyboardDraft}
                /></div>
              </div>
              {(reviewOpen || (keyboardEnabled && bounds && history)) && <div className="labeling-inspectors">
              {reviewOpen && (
                <ReviewQueuePanel projectId={project.id} mediaId={activeMediaId} revision={history?.base.revision}
                  blocked={!canEdit || dirty || geometryDraft || conflict} canNavigate={canNavigate} onSelectMedia={selectMedia} onSavingChange={setBusy} />
              )}
              {keyboardEnabled && bounds && history && (
                <KeyboardAnnotationPanel
                  key={`${activeMedia.id}:${history.base.revision}:${requestedLabel.annotationId ?? ''}`}
                  bounds={bounds}
                  annotations={annotations}
                  classes={project.classes}
                  activeClassId={activeClassId}
                  onChange={record}
                  onOverlay={setOverlay}
                  onDraftChange={setKeyboardDraft}
                  initialAnnotationId={activeMedia.id === requestedLabel.mediaId ? requestedLabel.annotationId : undefined}
                  disabled={busy || mouseDraft}
                />
              )}
              </div>}
            </>
          ) : (
            <div className="inspection-empty canvas-well grow">
              <ImageIcon size={30} aria-hidden="true" />
              <span>{isLoadingMedia ? 'Loading images…' : 'Upload or select an image to start labeling.'}</span>
            </div>
          )}
        </div>
      </div>

      <LabelingCommands open={commandsOpen} onOpenChange={setCommandsOpen} commands={commands}
        onCloseFocus={() => {
          const opener = commandsOpener.current;
          if (opener?.isConnected && !opener.matches(':disabled')) opener.focus();
          else commandsButton.current?.focus();
        }}
        shortcuts={shortcuts} onShortcutsChange={setShortcuts} />

      <DatasetImportDialog projectId={project.id} open={importOpen} onClose={() => setImportOpen(false)} onImported={() => void loadMedia()} />
      {annotationImport && <AnnotationImportDialog
        project={project}
        mediaId={activeMediaId}
        file={annotationImport.file}
        preview={annotationImport.preview}
        onClose={() => setAnnotationImport(undefined)}
        onImported={async (result) => {
          setAnnotationImport(undefined);
          setSnapshot(activeMediaId, await fetchMediaAnnotations(activeMediaId));
          if (result.new_classes_created.length) {
            const updated = await getProject(project.id);
            onProjectChange(updated);
            if (!activeClassId) setActiveClassId(updated.classes[0]?.id ?? '');
          }
          setMediaAssets((previous) => previous.map((media) => media.id === activeMediaId
            ? { ...media, annotation_status: 'completed' } : media));
          setStatus(`Imported ${result.imported_annotations} annotations.`);
        }}
      />}
      {cocoImportOpen && <CocoImportDialog project={project} onClose={() => setCocoImportOpen(false)}
        onImported={(ids) => {
          const touched = new Set(ids);
          setHistories((current) => Object.fromEntries(Object.entries(current).filter(([id, draft]) => !touched.has(id) || draft.current)));
          void loadMedia();
        }} />}
      <ExportDatasetModal
        projectId={project.id}
        projectName={project.name}
        isOpen={isExportModalOpen}
        onClose={() => setIsExportModalOpen(false)}
      />

      <QualityLinterModal
        projectId={project.id}
        isOpen={isLinterModalOpen}
        onClose={() => setIsLinterModalOpen(false)}
        onOpenIssue={canNavigate ? (mediaId, annotationId) => {
          selectMedia(mediaId);
          setRequestedLabel({ mediaId, annotationId });
          if (annotationId) {
            setKeyboardEnabled(true);
            setReviewOpen(false);
          }
          setIsLinterModalOpen(false);
        } : undefined}
      />

      {isCameraModalOpen && (
        <CameraManagerModal
          projectId={project.id}
          onClose={() => setIsCameraModalOpen(false)}
          onSnapshotCaptured={async () => {
            await loadMedia();
          }}
        />
      )}

      {isSearchModalOpen && (
        <SemanticSearchModal
          projectId={project.id}
          isOpen={isSearchModalOpen}
          onClose={() => setIsSearchModalOpen(false)}
          onSelectMedia={(id) => {
            const idx = mediaAssets.findIndex((m) => m.id === id);
            if (idx !== -1) {
              selectMedia(id);
              setIsSearchModalOpen(false);
            }
          }}
        />
      )}
    </div>
  );
};
