import type { MediaAsset } from '@vision-studio/shared-types';
import { ArrowLeft, Image as ImageIcon, Upload } from 'lucide-react';
import { getMediaThumbnailUrl } from '@/features/media/api/mediaApi';
import { Button } from '@/shared/components/ui/button';
import type { AnnotationHistory } from './annotationHistory';

interface Props {
  mediaAssets: MediaAsset[];
  activeMediaIndex: number;
  isLoadingMedia: boolean;
  histories: Record<string, AnnotationHistory>;
  busy: boolean;
  canNavigate: boolean;
  cocoImportDisabled: boolean;
  onBackToDashboard: () => void;
  onUpload: () => void;
  onImport: () => void;
  onImportCoco: () => void;
  onSelectMedia: (id: string) => void;
}

export function LabelingMediaPanel({
  mediaAssets, activeMediaIndex, isLoadingMedia, histories, busy, canNavigate, cocoImportDisabled,
  onBackToDashboard, onUpload, onImport, onImportCoco, onSelectMedia,
}: Props) {
  return (
    <aside className="labeling-library" aria-label="Image library">
        <div className="labeling-library-header">
          <Button
            variant="ghost"
            size="sm"
            disabled={busy}
            onClick={onBackToDashboard}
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
            onClick={onUpload}
            className="w-full"
          >
            <Upload size={15} aria-hidden="true" /> Upload images
          </Button>
        </div>

        <div className="px-3 pb-3">
          <Button size="sm" variant="outline" className="w-full" onClick={onImport}>Import folder or ZIP</Button>
          <Button size="sm" variant="outline" className="mt-2 w-full" disabled={cocoImportDisabled} onClick={onImportCoco}>Import COCO annotations</Button>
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
                  onClick={() => onSelectMedia(media.id)}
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
  );
}
