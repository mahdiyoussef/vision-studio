import { render, screen, fireEvent } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { PipelineBuilder } from './PipelineBuilder';

describe('PipelineBuilder', () => {
  it('renders pipeline steps and handles step removal', () => {
    const handlePipelineChange = vi.fn();

    render(
      <PipelineBuilder
        pipeline={[
          { name: 'HorizontalFlip', params: { p: 0.5 } },
          { name: 'RandomRotate90', params: { p: 0.5 } },
        ]}
        onPipelineChange={handlePipelineChange}
      />
    );

    expect(screen.getByTestId('pipeline-step-0')).toBeInTheDocument();
    expect(screen.getByTestId('pipeline-step-1')).toBeInTheDocument();
    expect(screen.getByText('HorizontalFlip')).toBeInTheDocument();
    expect(screen.getByText('RandomRotate90')).toBeInTheDocument();

    // Click remove button on step 0
    const removeBtn = screen.getByTestId('btn-remove-step-0');
    fireEvent.click(removeBtn);

    expect(handlePipelineChange).toHaveBeenCalledWith([{ name: 'RandomRotate90', params: { p: 0.5 } }]);
  });
});
