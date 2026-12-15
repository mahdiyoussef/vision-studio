import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { Project } from '@vision-studio/shared-types';
import { applyExternalAnnotations } from '@/services/studioApi';
import { AnnotationImportDialog } from './AnnotationImportDialog';

vi.mock('@/services/studioApi', () => ({
  applyExternalAnnotations: vi.fn(),
}));

it('maps imported labels and cancels without applying geometry', async () => {
  vi.mocked(applyExternalAnnotations).mockResolvedValue({
    status: 'success',
    imported_annotations: 1,
    new_classes_created: [],
  });
  const project = {
    id: 'project',
    name: 'Project',
    task_type: 'detection',
    classes: [{ id: 'car', name: 'car', color: '#fff' }],
  } as Project;
  const file = new File(['{}'], 'labels.json', { type: 'application/json' });
  const onImported = vi.fn();
  const onClose = vi.fn();
  render(
    <AnnotationImportDialog
      project={project}
      mediaId="media"
      file={file}
      preview={{
        format: 'labelme',
        media_id: 'media',
        revision: 'revision',
        ready: 1,
        categories: [{ name: 'car', class_id: 'car', count: 1 }],
        shapes: [{
          index: 0,
          class_name: 'car',
          class_id: 'car',
          annotation_type: 'box',
          bbox: { x: 10, y: 10, w: 20, h: 20 },
          area: 400,
          status: 'mapped',
        }],
        losses: [],
      }}
      onClose={onClose}
      onImported={onImported}
    />,
  );
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
  expect(onClose).toHaveBeenCalled();
  expect(applyExternalAnnotations).not.toHaveBeenCalled();

  fireEvent.click(screen.getByRole('button', { name: 'Import reviewed annotations' }));
  await waitFor(() => expect(applyExternalAnnotations).toHaveBeenCalledWith(
    'project',
    'media',
    file,
    { car: 'car' },
    'revision',
  ));
  expect(onImported).toHaveBeenCalled();
});
