import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { ApiError } from '@/services/apiClient';
import { createAugmentationRecipe, fetchAugmentationRecipes, previewAugmentation } from '@/features/augmentation/api/augmentationApi';
import { fetchProjectMedia } from '@/features/media/api/mediaApi';
import { AugmentationStudioView } from './AugmentationStudioView';

vi.mock('@/features/augmentation/api/augmentationApi', () => ({
  createAugmentationRecipe: vi.fn(),
  fetchAugmentationRecipes: vi.fn(),
  previewAugmentation: vi.fn(),
}));
vi.mock('@/features/media/api/mediaApi', () => ({ fetchProjectMedia: vi.fn() }));

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(fetchProjectMedia).mockResolvedValue([]);
  vi.mocked(fetchAugmentationRecipes).mockResolvedValue([]);
  vi.mocked(previewAugmentation).mockResolvedValue({
    transformed_image_base64: 'fixture-data', transformed_annotations: [],
  });
});

it('announces a failed preview and renders the next successful response', async () => {
  vi.mocked(previewAugmentation).mockRejectedValueOnce(new ApiError('Check the transform probability.', 'validation_failed', 422));
  render(<AugmentationStudioView projectId="project" />);
  expect(await screen.findByRole('alert')).toHaveTextContent('Check the transform probability.');
  const firstSignal = vi.mocked(previewAugmentation).mock.calls[0][3];
  fireEvent.click(screen.getByRole('button', { name: 'Preview Transform' }));
  expect(firstSignal?.aborted).toBe(true);
  expect(await screen.findByRole('img', { name: /transformed/i })).toBeVisible();
  expect(screen.queryByRole('alert')).toBeNull();
});

it('keeps a rejected recipe name editable in the save dialog', async () => {
  vi.mocked(createAugmentationRecipe).mockRejectedValueOnce(new ApiError('This recipe is invalid.', 'validation_failed', 422));
  render(<AugmentationStudioView projectId="project" />);
  await screen.findByRole('img', { name: /transformed/i });
  fireEvent.click(screen.getByTestId('btn-open-save-recipe'));
  const name = screen.getByRole('textbox', { name: 'Recipe Name' });
  fireEvent.change(name, { target: { value: 'My recipe' } });
  fireEvent.click(screen.getByTestId('btn-confirm-save-recipe'));
  expect(await screen.findByRole('alert')).toHaveTextContent('This recipe is invalid.');
  expect(name).toHaveValue('My recipe');
  expect(screen.getByTestId('btn-confirm-save-recipe')).toBeEnabled();
});
