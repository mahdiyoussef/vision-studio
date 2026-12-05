import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { BeforeAfterPreview } from './BeforeAfterPreview';

it('positions each overlay using the displayed image’s natural dimensions', () => {
  const annotation = { annotation_type: 'box', bbox: { x: 100, y: 40, w: 200, h: 100 } };
  render(<BeforeAfterPreview isLoading={false} previewData={{
    original_image_base64: '/original.jpg', transformed_image_base64: '/transformed.jpg',
    original_annotations: [annotation], transformed_annotations: [annotation],
  }} />);
  const original = screen.getByRole('img', { name: 'Original Preview' });
  const transformed = screen.getByRole('img', { name: 'Transformed Preview' });
  Object.defineProperties(original, { naturalWidth: { value: 800 }, naturalHeight: { value: 500 } });
  Object.defineProperties(transformed, { naturalWidth: { value: 400 }, naturalHeight: { value: 200 } });
  fireEvent.load(original);
  fireEvent.load(transformed);
  expect(screen.getByTestId('original-bbox-0')).toHaveStyle({ insetInlineStart: '12.5%', insetBlockStart: '8%', width: '25%' });
  expect(screen.getByTestId('tx-bbox-0')).toHaveStyle({ insetInlineStart: '25%', insetBlockStart: '20%', width: '50%' });
});

it('shows an accessible message for an unreadable preview and recovers with the next source', () => {
  const { rerender } = render(<BeforeAfterPreview isLoading={false} previewData={{
    transformed_image_base64: '/broken.png', transformed_annotations: [],
  }} />);
  fireEvent.error(screen.getByRole('img', { name: 'Transformed Preview' }));
  expect(screen.getByRole('status')).toHaveTextContent('Could not load this preview');
  rerender(<BeforeAfterPreview isLoading={false} previewData={{
    transformed_image_base64: '/recovered.png', transformed_annotations: [],
  }} />);
  expect(screen.getByRole('img', { name: 'Transformed Preview' })).toHaveAttribute('src', '/recovered.png');
});
