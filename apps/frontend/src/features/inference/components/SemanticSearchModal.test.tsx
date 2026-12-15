import { fireEvent, render, screen } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { SemanticSearchModal } from './SemanticSearchModal';

vi.mock('@/services/studioApi', () => ({
  searchSemanticImages: vi.fn().mockResolvedValue({
    query: 'crowded street',
    total_results: 1,
    results: [
      { id: 'm-1', filename: 'street1.jpg', similarity_score: 0.92 },
    ],
  }),
  listImageClusters: vi.fn().mockResolvedValue({
    project_id: 'proj-1',
    clusters: [
      { cluster_id: 0, size: 5, member_ids: ['m-1', 'm-2'] },
      { cluster_id: 1, size: 8, member_ids: ['m-3', 'm-4'] },
    ],
  }),
}));

describe('SemanticSearchModal', () => {
  it('renders search modal and auto-cluster tab', () => {
    render(<SemanticSearchModal projectId="proj-1" isOpen={true} onClose={() => {}} />);
    expect(screen.getByText(/Local Semantic Search & Auto-Clustering/i)).toBeInTheDocument();
    expect(screen.getByText(/Auto-Clusters/i)).toBeInTheDocument();
  });

  it('exposes matching images as accessible actions', async () => {
    const select = vi.fn();
    render(<SemanticSearchModal projectId="proj-1" isOpen onClose={() => {}} onSelectMedia={select} />);
    fireEvent.change(screen.getByRole('textbox', { name: 'Visual search' }), { target: { value: 'crowded street' } });
    fireEvent.click(screen.getByRole('button', { name: /^Search$/ }));
    const result = await screen.findByRole('button', { name: 'street1.jpg 92% match' });
    result.focus();
    expect(result).toHaveFocus();
    fireEvent.click(result);
    expect(select).toHaveBeenCalledWith('m-1');
  });
});
