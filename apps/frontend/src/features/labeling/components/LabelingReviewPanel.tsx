import type { ComponentProps } from 'react';
import { KeyboardAnnotationPanel } from './KeyboardAnnotationPanel';
import { ReviewQueuePanel } from './ReviewQueuePanel';

interface Props {
  review: ComponentProps<typeof ReviewQueuePanel> | null;
  keyboard: { key: string; props: ComponentProps<typeof KeyboardAnnotationPanel> } | null;
}

export function LabelingReviewPanel({ review, keyboard }: Props) {
  if (!review && !keyboard) return null;
  return (
    <div className="labeling-inspectors">
      {review && <ReviewQueuePanel {...review} />}
      {keyboard && <KeyboardAnnotationPanel key={keyboard.key} {...keyboard.props} />}
    </div>
  );
}
