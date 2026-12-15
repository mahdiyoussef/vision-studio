import { useState } from 'react';
import type { PreviewResponse } from '@/features/augmentation/api/augmentationApi';

type Annotations = PreviewResponse['transformed_annotations'];

interface PreviewFrameProps {
  title: 'Original' | 'Transformed';
  source?: string;
  annotations?: Annotations;
  empty: string;
}

function PreviewFrame({ title, source, annotations = [], empty }: PreviewFrameProps) {
  const [loaded, setLoaded] = useState<{ source: string; width: number; height: number }>();
  const [failedSource, setFailedSource] = useState<string>();
  const dimensions = loaded?.source === source ? loaded : undefined;
  const failed = source !== undefined && failedSource === source;
  const transformed = title === 'Transformed';
  return (
    <figure className="comparison-frame">
      <figcaption>{title}</figcaption>
      <div className="comparison-image" data-testid={transformed ? 'transformed-preview-panel' : undefined}>
        {source && !failed ? (
          <div className="comparison-image-content">
            <img src={source} alt={`${title} Preview`} data-testid={transformed ? 'transformed-img' : undefined}
              onError={() => setFailedSource(source)}
              onLoad={({ currentTarget }) => setLoaded({ source, width: currentTarget.naturalWidth, height: currentTarget.naturalHeight })} />
            {dimensions?.width && dimensions.height ? annotations.map(({ bbox }, index) => (
              <span
                key={index}
                className="comparison-box"
                aria-hidden="true"
                data-testid={transformed ? `tx-bbox-${index}` : `original-bbox-${index}`}
                style={{
                  insetInlineStart: `${bbox.x / dimensions.width * 100}%`,
                  insetBlockStart: `${bbox.y / dimensions.height * 100}%`,
                  width: `${bbox.w / dimensions.width * 100}%`,
                  height: `${bbox.h / dimensions.height * 100}%`,
                }}
              />
            )) : null}
          </div>
        ) : <p role={failed ? 'status' : undefined}>{failed ? 'Could not load this preview' : empty}</p>}
      </div>
    </figure>
  );
}

export function BeforeAfterPreview({ previewData, isLoading }: { previewData: PreviewResponse | null; isLoading: boolean }) {
  return (
    <div className="comparison-frames" aria-busy={isLoading}>
      <PreviewFrame title="Original" source={previewData?.original_image_base64} annotations={previewData?.original_annotations}
        empty={isLoading ? 'Loading source image…' : 'No source preview'} />
      <PreviewFrame title="Transformed" source={previewData?.transformed_image_base64} annotations={previewData?.transformed_annotations}
        empty={isLoading ? 'Applying transforms…' : 'Run a preview to compare results'} />
    </div>
  );
}
