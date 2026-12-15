import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { importStacRaster, previewStacRaster, searchStac } from '@/features/geoai/api/geoApi';
import { StacSearchDialog } from './StacSearchDialog';

vi.mock('@/features/geoai/api/geoApi', () => ({
  importStacRaster: vi.fn(), previewStacRaster: vi.fn(), searchStac: vi.fn(),
}));

it('shows unknown cloud cover and imports only the chosen window after preview', async () => {
  const bounds = { west: -7.6, south: 33.9, east: -7.5, north: 34 };
  vi.mocked(searchStac).mockResolvedValue({
    items: [{
      id: 'sample', collection: 'sentinel-2-l2a', title: null, datetime: '2025-03-02T01:02:03Z',
      platform: 'sentinel-2', cloud: null, license: 'CC0', assets: [{ key: 'visual', title: 'True color' }],
    }],
    more: false,
  });
  vi.mocked(previewStacRaster).mockResolvedValue({
    bounds, preview_png: 'iVBORw0KGgo=', metadata: {
      format: 'GTiff', crs: 'EPSG:4326', affine: [1, 0, 0, 0, -1, 0], pixel_size: [1, 1],
      rotated: false, nodata: [0], original_dimensions: [200, 200], display_dimensions: [60, 60],
      display_crs: 'EPSG:4326', display_affine: [1, 0, 0, 0, -1, 0], georeference: 'embedded', sha256: 'fixture',
    },
  });
  vi.mocked(importStacRaster).mockResolvedValue({ media_id: 'selected-raster' });
  const imported = vi.fn();
  render(<StacSearchDialog projectId="project" initialBounds={bounds} onClose={vi.fn()} onImported={imported} />);
  fireEvent.change(screen.getByLabelText('Start date'), { target: { value: '2025-03-01' } });
  fireEvent.change(screen.getByLabelText('End date'), { target: { value: '2025-03-04' } });
  fireEvent.click(screen.getByRole('button', { name: 'Search catalog' }));
  expect(await screen.findByRole('option', { name: /Cloud cover unknown/ })).toBeVisible();
  fireEvent.change(screen.getByRole('combobox', { name: 'Catalog item' }), { target: { value: 'sample' } });
  const importButton = screen.getByRole('button', { name: 'Import selected window' });
  expect(importButton).toBeDisabled();
  fireEvent.click(screen.getByRole('button', { name: 'Preview selected window' }));
  expect(await screen.findByRole('img', { name: 'Selected satellite raster window' })).toBeVisible();
  fireEvent.click(importButton);
  expect(importStacRaster).toHaveBeenCalledWith('project', { collection: 'sentinel-2-l2a', item_id: 'sample', asset: 'visual', bounds });
  await waitFor(() => expect(imported).toHaveBeenCalledWith('selected-raster'));
});
