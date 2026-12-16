import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { ReviewQueuePanel } from './ReviewQueuePanel';
import {
  fetchMediaReviewHistory,
  fetchReviewQueue,
  fetchReviewSubmissions,
  submitMediaReview,
} from '@/services/studioApi';

vi.mock('@/services/studioApi', () => ({
  fetchReviewQueue: vi.fn(),
  fetchMediaReviewHistory: vi.fn(),
  submitMediaReview: vi.fn(),
  fetchReviewSubmissions: vi.fn(),
  createReviewAssignment: vi.fn(),
  adjudicateReviewSubmission: vi.fn(),
}));

const revision = '"revision"';
const onSelectMedia = vi.fn();
const props = { projectId: 'p', mediaId: 'image-1', revision, blocked: false, canNavigate: true, onSelectMedia };

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(fetchReviewQueue).mockResolvedValue([
    { media_id: 'image-1', filename: 'ready.png', annotation_status: 'completed', review_status: 'pending' },
    { media_id: 'image-2', filename: 'done.png', annotation_status: 'completed', review_status: 'approved' },
  ]);
  vi.mocked(fetchMediaReviewHistory).mockResolvedValue([]);
  vi.mocked(fetchReviewSubmissions).mockResolvedValue([]);
});

it('filters and navigates with labeled controls', async () => {
  render(<ReviewQueuePanel {...props} />);
  await screen.findByRole('button', { name: /done.png/ });
  fireEvent.change(screen.getByRole('combobox', { name: 'Review status' }), { target: { value: 'approved' } });
  expect(screen.queryByRole('button', { name: /ready.png/ })).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: /done.png/ }));
  expect(onSelectMedia).toHaveBeenCalledWith('image-2');
});

it('requires saved geometry, reviewer identity and notes when requesting changes', async () => {
  const { rerender } = render(<ReviewQueuePanel {...props} blocked />);
  await screen.findByText('No review decisions yet.');
  fireEvent.change(screen.getByRole('textbox', { name: 'Reviewer name' }), { target: { value: ' QA ' } });
  expect(screen.getByRole('button', { name: 'Approve image' })).toBeDisabled();
  rerender(<ReviewQueuePanel {...props} />);
  expect(screen.getByRole('button', { name: 'Request changes' })).toBeDisabled();
  fireEvent.change(screen.getByRole('textbox', { name: 'Review notes' }), { target: { value: ' Adjust the edge ' } });
  vi.mocked(fetchMediaReviewHistory).mockResolvedValue([{
    id: 'decision', status: 'changes_requested', notes: 'Adjust the edge', reviewer_name: 'QA',
    annotation_revision: revision, created_at: '2026-11-19T00:00:00Z',
  }]);
  fireEvent.click(screen.getByRole('button', { name: 'Request changes' }));
  await waitFor(() => expect(submitMediaReview).toHaveBeenCalledWith('p', 'image-1', 'changes_requested', 'Adjust the edge', 'QA', revision));
  await screen.findByText('Changes requested · QA');
});

it('retains reviewer notes if the API rejects a stale decision', async () => {
  vi.mocked(submitMediaReview).mockRejectedValue(new Error('The annotations changed.'));
  render(<ReviewQueuePanel {...props} />);
  await screen.findByText('No review decisions yet.');
  fireEvent.change(screen.getByRole('textbox', { name: 'Reviewer name' }), { target: { value: 'QA' } });
  fireEvent.change(screen.getByRole('textbox', { name: 'Review notes' }), { target: { value: 'Review notes' } });
  fireEvent.click(screen.getByRole('button', { name: 'Approve image' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('The annotations changed.');
  expect(screen.getByRole('textbox', { name: 'Review notes' })).toHaveValue('Review notes');
});
