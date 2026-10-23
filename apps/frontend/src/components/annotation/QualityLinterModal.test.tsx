import { render, screen } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { QualityLinterModal } from './QualityLinterModal';

vi.mock('@/api/studioApi', () => ({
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
});

