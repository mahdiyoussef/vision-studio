import React from 'react';
import { PreviewResponse } from '@/api/augmentationApi';
import { Image as ImageIcon, RefreshCw } from 'lucide-react';

interface BeforeAfterPreviewProps {
  previewData: PreviewResponse | null;
  isLoading: boolean;
}

export const BeforeAfterPreview: React.FC<BeforeAfterPreviewProps> = ({ previewData, isLoading }) => {
  return (
    <div className="grid grid-cols-2 gap-4 h-full">
      {/* Original Image Panel */}
      <div className="p-3 bg-slate-900 border border-slate-800 rounded-lg flex flex-col justify-between">
        <div className="text-xs font-semibold text-slate-300 pb-2 border-b border-slate-800 flex items-center gap-1.5">
          <ImageIcon className="h-3.5 w-3.5 text-slate-400" /> Original Image + BBox
        </div>

        <div className="flex-1 flex items-center justify-center my-3 relative overflow-hidden bg-slate-950 rounded border border-slate-800/80">
          {previewData?.original_image_base64 ? (
            <div className="relative inline-block">
              <img
                src={previewData.original_image_base64}
                alt="Original Preview"
                className="max-h-[280px] object-contain rounded"
              />
              {/* Overlay sample bbox */}
              <div
                className="absolute border-2 border-blue-500 bg-blue-500/20"
                style={{ top: '16.6%', left: '12.5%', width: '50%', height: '50%' }}
              />
            </div>
          ) : (
            <span className="text-xs text-slate-500">Original sample image</span>
          )}
        </div>
      </div>

      {/* Transformed Image Panel */}
      <div className="p-3 bg-slate-900 border border-slate-800 rounded-lg flex flex-col justify-between">
        <div className="text-xs font-semibold text-slate-300 pb-2 border-b border-slate-800 flex items-center justify-between">
          <span className="flex items-center gap-1.5 text-emerald-400">
            <SparklesIcon className="h-3.5 w-3.5" /> Transformed Preview
          </span>
          {isLoading && <RefreshCw className="h-3.5 w-3.5 animate-spin text-slate-400" />}
        </div>

        <div className="flex-1 flex items-center justify-center my-3 relative overflow-hidden bg-slate-950 rounded border border-slate-800/80" data-testid="transformed-preview-panel">
          {previewData?.transformed_image_base64 ? (
            <div className="relative inline-block">
              <img
                src={previewData.transformed_image_base64}
                alt="Transformed Preview"
                data-testid="transformed-img"
                className="max-h-[280px] object-contain rounded"
              />
              {/* Overlay transformed bboxes */}
              {previewData.transformed_annotations.map((ann, idx) => (
                <div
                  key={idx}
                  data-testid={`tx-bbox-${idx}`}
                  className="absolute border-2 border-emerald-400 bg-emerald-400/20"
                  style={{
                    left: `${(ann.bbox.x / 400) * 100}%`,
                    top: `${(ann.bbox.y / 300) * 100}%`,
                    width: `${(ann.bbox.w / 400) * 100}%`,
                    height: `${(ann.bbox.h / 300) * 100}%`,
                  }}
                />
              ))}
            </div>
          ) : (
            <span className="text-xs text-slate-500">
              {isLoading ? 'Applying Albumentations transforms...' : 'Click Preview to render transform'}
            </span>
          )}
        </div>
      </div>
    </div>
  );
};

function SparklesIcon(props: any) {
  return (
    <svg {...props} fill="none" viewBox="0 0 24 24" stroke="currentColor">
      <path
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth={2}
        d="M5 3v4M3 5h4M6 17v4m-2-2h4m5-16l2.286 6.857L21 12l-5.714 2.143L13 21l-2.286-6.857L5 12l5.714-2.143L13 3z"
      />
    </svg>
  );
}
