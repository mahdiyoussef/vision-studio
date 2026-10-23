import React, { useState, useEffect, useRef } from 'react';
import { Project, MediaAsset } from '@vision-studio/shared-types';
import { fetchProjectMedia, uploadProjectMedia, fetchMediaAnnotations, saveMediaAnnotations, getMediaFileUrl, getMediaThumbnailUrl } from '@/api/mediaApi';
import { AnnotationCanvas, CanvasAnnotation } from '@/components/annotation/AnnotationCanvas';
import { AutoLabelPanel } from '@/components/annotation/AutoLabelPanel';
import { ClassSelector } from '@/components/annotation/ClassSelector';
import { ExportDatasetModal } from '@/components/annotation/ExportDatasetModal';
import { QualityLinterModal } from '@/components/annotation/QualityLinterModal';
import { CameraManagerModal } from '@/components/annotation/CameraManagerModal';
import { SemanticSearchModal } from '@/components/media/SemanticSearchModal';
import { importExternalAnnotations, predictSam } from '@/api/studioApi';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import {
  Square,
  Pentagon,
  MousePointer,
  Save,
  Upload,
  Download,
  Image as ImageIcon,
  CheckCircle,
  Clock,
  ArrowLeft,
  ShieldAlert,
  FileCode,
  Wand2,
  Video,
  Search,
} from 'lucide-react';

interface LabelingStudioViewProps {
  project: Project;
  onBackToDashboard: () => void;
}

export const LabelingStudioView: React.FC<LabelingStudioViewProps> = ({
  project,
  onBackToDashboard,
}) => {
  const [mediaAssets, setMediaAssets] = useState<MediaAsset[]>([]);
  const [activeMediaIndex, setActiveMediaIndex] = useState<number>(0);
  const [isLoadingMedia, setIsLoadingMedia] = useState(true);

  // Tools & Annotations State
  const [activeTool, setActiveTool] = useState<'select' | 'box' | 'polygon'>('box');
  const [activeClassId, setActiveClassId] = useState<string>(project.classes[0]?.id || '');
  const [annotations, setAnnotations] = useState<CanvasAnnotation[]>([]);
  const [isSaving, setIsSaving] = useState(false);

  // Export & Linter Modals
  const [isExportModalOpen, setIsExportModalOpen] = useState(false);
  const [isLinterModalOpen, setIsLinterModalOpen] = useState(false);
  const [isCameraModalOpen, setIsCameraModalOpen] = useState(false);
  const [isSearchModalOpen, setIsSearchModalOpen] = useState(false);
  const [isSamRunning, setIsSamRunning] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const annotationFileInputRef = useRef<HTMLInputElement | null>(null);

  const activeMedia = mediaAssets[activeMediaIndex] || null;

  const handleRunSamWand = async () => {
    if (!activeMedia) return;
    setIsSamRunning(true);
    try {
      const imgW = activeMedia.width || 640;
      const imgH = activeMedia.height || 480;
      const res = await predictSam(activeMedia.id, [[imgW / 2, imgH / 2]], [1]);
      if (res.polygons && res.polygons.length > 0) {
        const poly = res.polygons[0];
        const newAnn: CanvasAnnotation = {
          id: `sam_${Date.now()}`,
          project_class_id: activeClassId,
          annotation_type: 'polygon',
          coordinates: { points: poly.map(([x, y]) => ({ x, y })) },
          bbox: res.bbox,
          area: res.area,
        };
        setAnnotations((prev) => [...prev, newAnn]);
      }
    } catch (err) {
      console.error('SAM 2 prediction failed:', err);
    } finally {
      setIsSamRunning(false);
    }
  };

  const loadMedia = async () => {
    setIsLoadingMedia(true);
    try {
      const data = await fetchProjectMedia(project.id);
      setMediaAssets(data);
      if (data.length > 0) {
        setActiveMediaIndex(0);
      }
    } catch (err) {
      console.error('Failed to load media:', err);
    } finally {
      setIsLoadingMedia(false);
    }
  };

  useEffect(() => {
    loadMedia();
  }, [project.id]);

  // Load annotations when active media changes
  useEffect(() => {
    if (!activeMedia) return;
    fetchMediaAnnotations(activeMedia.id)
      .then((data) => {
        setAnnotations(
          data.map((ann) => ({
            id: ann.id,
            project_class_id: ann.project_class_id,
            annotation_type: ann.annotation_type,
            coordinates: ann.coordinates,
            bbox: ann.bbox,
            area: ann.area,
          }))
        );
      })
      .catch((err) => console.error('Failed to load annotations:', err));
  }, [activeMedia?.id]);

  const handleBulkUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!e.target.files || e.target.files.length === 0) return;
    try {
      await uploadProjectMedia(project.id, e.target.files);
      await loadMedia();
    } catch (err) {
      console.error('Upload failed:', err);
    }
  };

  const handleImportAnnotationFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!e.target.files || e.target.files.length === 0 || !activeMedia) return;
    try {
      const res = await importExternalAnnotations(project.id, activeMedia.id, e.target.files[0]);
      alert(`Imported ${res.imported_annotations} annotations from external file.`);
      const data = await fetchMediaAnnotations(activeMedia.id);
      setAnnotations(
        data.map((ann) => ({
          id: ann.id,
          project_class_id: ann.project_class_id,
          annotation_type: ann.annotation_type as any,
          coordinates: ann.coordinates,
          bbox: ann.bbox,
          area: ann.area,
        }))
      );
    } catch (err: any) {
      alert(err.message || 'Failed to import annotations');
    }
  };

  const handleSaveAnnotations = async () => {
    if (!activeMedia) return;
    setIsSaving(true);
    try {
      await saveMediaAnnotations(
        activeMedia.id,
        annotations.map((ann) => ({
          project_class_id: ann.project_class_id,
          annotation_type: ann.annotation_type,
          coordinates: ann.coordinates,
          bbox: ann.bbox,
          area: ann.area,
          is_model_generated: false,
        }))
      );

      // Update local asset status badge
      setMediaAssets((prev) =>
        prev.map((m, idx) =>
          idx === activeMediaIndex ? { ...m, annotation_status: annotations.length > 0 ? 'completed' : 'unannotated' } : m
        )
      );
    } catch (err: any) {
      alert(err.message || 'Failed to save annotations');
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="flex h-screen bg-slate-950 text-slate-100 overflow-hidden">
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
      <div className="w-64 border-r border-slate-800 bg-slate-900/80 flex flex-col justify-between">
        <div>
          <div className="p-4 border-b border-slate-800 flex items-center justify-between">
            <Button
              variant="ghost"
              size="sm"
              onClick={onBackToDashboard}
              className="text-xs text-slate-400 hover:text-slate-200"
            >
              <ArrowLeft className="h-4 w-4 mr-1" /> Dashboard
            </Button>
            <span className="text-xs font-semibold text-slate-300">
              {mediaAssets.length} Assets
            </span>
          </div>

          <div className="p-3">
            <Button
              data-testid="btn-upload-images"
              size="sm"
              onClick={() => fileInputRef.current?.click()}
              className="w-full bg-blue-600 hover:bg-blue-500 text-white text-xs"
            >
              <Upload className="h-3.5 w-3.5 mr-1.5" /> Upload Image Folder
            </Button>
          </div>

          {/* Media Grid List */}
          <div className="overflow-y-auto max-h-[calc(100vh-140px)] px-3 space-y-2">
            {isLoadingMedia ? (
              <div className="text-center py-6 text-xs text-slate-500">Loading assets...</div>
            ) : (
              mediaAssets.map((media, idx) => {
                const isActive = idx === activeMediaIndex;
                return (
                  <div
                    key={media.id}
                    onClick={() => setActiveMediaIndex(idx)}
                    data-testid={`media-thumb-${media.id}`}
                    className={`p-2 rounded-lg border cursor-pointer transition-all flex items-center gap-2.5 ${
                      isActive
                        ? 'bg-blue-600/10 border-blue-500/50 ring-1 ring-blue-500/30'
                        : 'bg-slate-950/40 border-slate-800 hover:bg-slate-800/50'
                    }`}
                  >
                    <div className="w-10 h-10 rounded bg-slate-800 flex items-center justify-center overflow-hidden shrink-0 border border-slate-700/50">
                      {media.thumbnail_path ? (
                        <img
                          src={getMediaThumbnailUrl(media.id)}
                          alt={media.filename}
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
                      <div className="flex items-center gap-1 mt-1">
                        {media.annotation_status === 'completed' ? (
                          <Badge variant="outline" className="text-[10px] bg-emerald-500/10 border-emerald-500/30 text-emerald-400 py-0 px-1.5">
                            <CheckCircle className="h-2.5 w-2.5 mr-1" /> Labeled
                          </Badge>
                        ) : (
                          <Badge variant="outline" className="text-[10px] bg-amber-500/10 border-amber-500/30 text-amber-400 py-0 px-1.5">
                            <Clock className="h-2.5 w-2.5 mr-1" /> Unlabeled
                          </Badge>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>
      </div>

      {/* Main Studio Area */}
      <div className="flex-1 flex flex-col">
        {/* Top Control Bar */}
        <div className="h-14 border-b border-slate-800 bg-slate-900/90 px-4 flex items-center justify-between">
          <div className="flex items-center gap-3">
            {/* Annotation Tool Modes */}
            <div className="flex bg-slate-950 border border-slate-800 rounded-lg p-0.5">
              <button
                onClick={() => setActiveTool('select')}
                className={`p-1.5 rounded ${activeTool === 'select' ? 'bg-slate-800 text-blue-400' : 'text-slate-400 hover:text-slate-200'}`}
                title="Select Tool"
              >
                <MousePointer className="h-4 w-4" />
              </button>

              <button
                onClick={() => setActiveTool('box')}
                data-testid="tool-box"
                className={`p-1.5 rounded ${activeTool === 'box' ? 'bg-slate-800 text-blue-400' : 'text-slate-400 hover:text-slate-200'}`}
                title="Bounding Box Tool"
              >
                <Square className="h-4 w-4" />
              </button>

              <button
                onClick={() => setActiveTool('polygon')}
                data-testid="tool-polygon"
                className={`p-1.5 rounded ${activeTool === 'polygon' ? 'bg-slate-800 text-blue-400' : 'text-slate-400 hover:text-slate-200'}`}
                title="Polygon Mask Tool"
              >
                <Pentagon className="h-4 w-4" />
              </button>
            </div>

            {/* Class Selector Bar */}
            <ClassSelector
              classes={project.classes}
              activeClassId={activeClassId}
              onSelectClass={(id) => setActiveClassId(id)}
            />
          </div>

          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={handleRunSamWand}
              disabled={isSamRunning || !activeMedia}
              className="border-indigo-500/30 text-indigo-400 hover:bg-indigo-500/10 text-xs"
              title="SAM 2: Auto-Segment foreground object at center"
            >
              <Wand2 className={`h-3.5 w-3.5 mr-1 ${isSamRunning ? 'animate-spin' : ''}`} />
              {isSamRunning ? 'Segmenting...' : 'SAM 2 Auto-Seg'}
            </Button>

            <Button
              variant="outline"
              size="sm"
              onClick={() => setIsCameraModalOpen(true)}
              className="border-sky-500/30 text-sky-400 hover:bg-sky-500/10 text-xs"
              title="Connect RTSP / IP Camera and grab frames"
            >
              <Video className="h-3.5 w-3.5 mr-1" /> RTSP Cameras
            </Button>

            <Button
              variant="outline"
              size="sm"
              onClick={() => setIsSearchModalOpen(true)}
              className="border-indigo-500/30 text-indigo-400 hover:bg-indigo-500/10 text-xs"
              title="Local Semantic Image Search & Clustering (F20)"
            >
              <Search className="h-3.5 w-3.5 mr-1" /> Semantic Search
            </Button>

            <Button
              variant="outline"
              size="sm"
              onClick={() => setIsLinterModalOpen(true)}
              className="border-amber-500/30 text-amber-400 hover:bg-amber-500/10 text-xs"
              title="Audit dataset annotations for bugs and noise"
            >
              <ShieldAlert className="h-3.5 w-3.5 mr-1" /> Quality Linter
            </Button>

            <Button
              variant="outline"
              size="sm"
              onClick={() => annotationFileInputRef.current?.click()}
              disabled={!activeMedia}
              className="border-slate-700 text-slate-300 hover:bg-slate-800 text-xs"
              title="Import Pascal VOC, CVAT XML, or LabelMe JSON"
            >
              <FileCode className="h-3.5 w-3.5 mr-1" /> Import VOC/XML
            </Button>

            <AutoLabelPanel mediaId={activeMedia?.id} classId={activeClassId} onPreview={setAnnotations} />
            <Button
              data-testid="btn-save-annotations"
              size="sm"
              onClick={handleSaveAnnotations}
              disabled={isSaving || !activeMedia}
              className="bg-emerald-600 hover:bg-emerald-500 text-white font-medium text-xs"
            >
              <Save className="h-3.5 w-3.5 mr-1.5" /> Save Annotations
            </Button>

            <Button
              data-testid="btn-open-export"
              size="sm"
              onClick={() => setIsExportModalOpen(true)}
              className="bg-blue-600 hover:bg-blue-500 text-white font-medium text-xs"
            >
              <Download className="h-3.5 w-3.5 mr-1.5" /> Export Dataset
            </Button>
          </div>
        </div>

        {/* Konva Annotation Canvas */}
        <div className="flex-1 relative">
          {activeMedia ? (
            <AnnotationCanvas
              imageUrl={getMediaFileUrl(activeMedia.id)}
              classes={project.classes}
              activeClassId={activeClassId}
              activeTool={activeTool}
              annotations={annotations}
              onAnnotationsChange={setAnnotations}
            />
          ) : (
            <div className="flex flex-col items-center justify-center h-full text-slate-500 text-xs">
              <ImageIcon className="h-10 w-10 mb-2 opacity-50" />
              <span>No image selected. Upload or select an asset from the left panel.</span>
            </div>
          )}
        </div>
      </div>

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
              setActiveMediaIndex(idx);
              setIsSearchModalOpen(false);
            }
          }}
        />
      )}
    </div>
  );
};
