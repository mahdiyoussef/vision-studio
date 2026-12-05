import { render, screen, fireEvent } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { CreateProjectWizard } from './CreateProjectWizard';

describe('CreateProjectWizard', () => {
  it('test_wizard_blocks_next_step_without_task_type_selected', () => {
    const handleSubmit = vi.fn();
    const handleClose = vi.fn();

    render(<CreateProjectWizard isOpen={true} onClose={handleClose} onSubmit={handleSubmit} />);

    // Fill Step 1 Project Name
    const inputName = screen.getByTestId('input-project-name');
    fireEvent.change(inputName, { target: { value: 'Test Project' } });

    // Click Next to proceed to Step 2
    const nextBtn = screen.getByTestId('btn-next-step');
    fireEvent.click(nextBtn);

    // Now on Step 2 (Select Task Type). Click Next without selecting a task type.
    fireEvent.click(screen.getByTestId('btn-next-step'));

    // Verify error message is shown and step is blocked
    expect(screen.getByTestId('wizard-error')).toHaveTextContent('Please select a computer vision task type.');
    expect(handleSubmit).not.toHaveBeenCalled();
  });
});
