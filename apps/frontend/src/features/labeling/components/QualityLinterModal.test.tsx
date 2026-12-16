import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { dismissLintFlag, runLinter } from '@/services/studioApi';
import { QualityLinterModal } from './QualityLinterModal';

vi.mock('@/services/studioApi', () => ({
  runLinter: vi.fn().mockResolvedValue({
    project_id: 'proj-1',
    total_annotations_scanned: 50,
    total_flags: 2,
    flags: [
      {
        id: 'flag-1',
        media_id: 'm-1',
        annotation_id: 'a-1',
        rule: 'DUPLICATE_BOX',
        severity: 'error',
        message: 'Duplicate box detected with IoU=0.95',
        dismissed: false,
        created_at: new Date().toISOString(),
      },
      {
        id: 'flag-2',
        media_id: 'm-2',
        annotation_id: 'a-2',
        rule: 'TINY_BOX',
        severity: 'warning',
        message: 'Box area is smaller than 16px',
        dismissed: false,
        created_at: new Date().toISOString(),
      },
    ],
  }),
  dismissLintFlag: vi.fn().mockResolvedValue({ dismissed: true }),
}));

describe('QualityLinterModal', () => {
  it('renders modal when open and displays scan button', () => {
    render(<QualityLinterModal projectId="proj-1" isOpen={true} onClose={() => {}} />);
    expect(screen.getByText(/Annotation Quality Linter/i)).toBeInTheDocument();
    expect(screen.getByText(/Run Quality Scan/i)).toBeInTheDocument();
  });

  it('opens the affected item and requires a keyboard-enterable dismissal reason', async () => {
    vi.mocked(runLinter).mockResolvedValue({
      project_id: 'proj-1',
      total_annotations_scanned: 1,
      total_flags: 1,
      flags: [{
        id: 'flag-1',
        media_id: 'm-1',
        annotation_id: 'a-1',
        rule: 'SEGMENTATION_NON_MASK_GEOMETRY',
        severity: 'warning',
        message: 'Use polygon or circle geometry.',
        dismissed: false,
        rule_version: 3,
        dismissal_reason: undefined,
        created_at: new Date().toISOString(),
      }],
      similar_images: [],
      dismissed_count: 0,
    });
    vi.mocked(dismissLintFlag).mockResolvedValue({
      id: 'flag-1',
      media_id: 'm-1',
      annotation_id: 'a-1',
      rule: 'SEGMENTATION_NON_MASK_GEOMETRY',
      severity: 'warning',
      message: 'Use polygon or circle geometry.',
      dismissed: true,
      rule_version: 3,
      dismissal_reason: 'Expected box review',
      created_at: new Date().toISOString(),
    });
    const openIssue = vi.fn();
    render(
      <QualityLinterModal
        projectId="proj-1"
        isOpen
        onClose={vi.fn()}
        onOpenIssue={openIssue}
      />,
    );
    fireEvent.click(screen.getByRole('button', { name: /Run Quality Scan/i }));
    fireEvent.click(await screen.findByRole('button', { name: 'Open annotation' }));
    expect(openIssue).toHaveBeenCalledWith('m-1', 'a-1');
    fireEvent.click(screen.getByRole('button', { name: 'Dismiss' }));
    fireEvent.change(screen.getByLabelText('Dismissal reason'), { target: { value: 'Expected box review' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save dismissal' }));
    await waitFor(() => expect(dismissLintFlag).toHaveBeenCalledWith(
      'proj-1',
      'flag-1',
      'Expected box review',
    ));
  });
});

