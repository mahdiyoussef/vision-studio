import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { _electron as electron, expect } from '@playwright/test';

if (!process.argv[2]) throw new Error('Provide the packaged Vision Studio executable.');
const executable = resolve(process.argv[2]);
const profile = await mkdtemp(join(tmpdir(), 'visionstudio-roadmap-qa-'));
let app;

async function launch() {
  app = await electron.launch({
    executablePath: executable, cwd: dirname(executable),
    chromiumSandbox: true, args: [`--user-data-dir=${profile}`], timeout: 15000,
  });
  const page = await app.firstWindow();
  await expect(page.getByTestId('status-text')).toHaveText('Backend: Connected', { timeout: 15000 });
  return page;
}

try {
  let page = await launch();
  await page.getByRole('button', { name: 'Start guided setup' }).press('Enter');
  const wizard = page.getByRole('dialog', { name: 'Create New CV Project' });
  await page.keyboard.type('Aerial recipe acceptance');
  await wizard.getByRole('button', { name: 'Next' }).press('Enter');
  await wizard.getByRole('button', { name: /Aerial Mapping/ }).press('Enter');
  await wizard.getByRole('button', { name: 'Next' }).press('Enter');
  await expect(wizard.getByText('Building', { exact: true })).toBeVisible();
  await wizard.getByRole('button', { name: 'Create Project' }).press('Enter');
  await page.getByRole('button', { name: 'Add practice image' }).press('Enter');
  await expect(page.getByText('Practice image added.', { exact: true })).toBeVisible();
  await expect(page.getByText('1 imported', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Open labeling tools' }).press('Enter');
  const keyboardLabeling = page.getByRole('button', { name: 'Keyboard labeling' });
  await expect(keyboardLabeling).toBeEnabled();
  await keyboardLabeling.press('Enter');
  const crosshair = page.getByRole('group', { name: 'Image crosshair' });
  await expect(crosshair).toBeFocused();
  for (const key of ['Shift+ArrowRight', 'Shift+ArrowDown', 'Enter', 'Shift+ArrowRight', 'Shift+ArrowDown', 'Enter']) {
    await page.keyboard.press(key);
  }
  await page.getByRole('button', { name: 'Apply shape' }).press('Enter');
  await expect(page.getByText('Annotation added.', { exact: true })).toBeVisible();
  const save = page.getByTestId('btn-save-annotations');
  await expect(save).toBeEnabled();
  await save.press('Enter');
  await expect(page.getByText('Annotations saved.', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Quick start', exact: true }).press('Enter');
  await expect(page.getByText('1 image with saved labels', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Check dataset' }).press('Enter');
  await expect(page.getByText(/1 images checked/)).toBeVisible();
  await page.getByRole('button', { name: 'Open dataset doctor' }).press('Enter');
  await expect(page.getByRole('heading', { name: 'Missing labels (0)' })).toBeVisible();
  await page.getByRole('button', { name: 'Create snapshot' }).press('Enter');
  await expect(page.getByText('Dataset v1 is available for review and training.')).toBeVisible();
  await page.getByRole('button', { name: 'Quick start', exact: true }).press('Enter');
  await page.getByRole('button', { name: 'Open GeoAI map' }).press('Enter');
  const map = page.getByRole('region', { name: 'GeoAI map' });
  await expect(map.locator('path[stroke="#76e0c2"]')).toHaveCount(1);
  await page.getByRole('combobox', { name: 'Detector' }).selectOption('demo');
  await page.getByRole('button', { name: 'Run detector' }).press('Enter');
  await expect(page.getByText(/Demo · 1 mapped detections/)).toBeVisible();

  await page.getByRole('button', { name: 'Import georeferenced raster', exact: true }).press('Enter');
  const raster = page.getByRole('dialog', { name: 'Import georeferenced raster' });
  await raster.getByLabel('Raster image').setInputFiles({
    name: 'placed.png', mimeType: 'image/png', buffer: await readFile('apps/frontend/public/recipes/practice-shapes.png'),
  });
  await raster.getByLabel('World file (optional)').setInputFiles({
    name: 'placed.pgw', mimeType: 'text/plain', buffer: Buffer.from('0.00001\n0\n0\n-0.00001\n-7.599995\n33.999995'),
  });
  await raster.getByRole('textbox', { name: 'Source CRS code' }).fill('EPSG:4326');
  await raster.getByRole('button', { name: 'Preview raster' }).press('Enter');
  await expect(raster.getByRole('img', { name: 'North-up raster preview in WGS84' })).toBeVisible();
  await raster.getByRole('button', { name: 'Import reprojected image' }).press('Enter');
  await expect(raster).toBeHidden();
  await expect(page.getByRole('combobox', { name: 'Project image' }).locator('option:checked')).toHaveText('placed.png');
  await expect.poll(() => map.locator('img.leaflet-image-layer').evaluate((image) => image.naturalWidth)).toBe(480);
  await page.locator('summary').filter({ hasText: 'Raster import metadata' }).press('Enter');
  await expect(page.getByText('World file', { exact: true })).toBeVisible();

  await app.close();
  app = undefined;
  page = await launch();
  await page.keyboard.press('Control+Shift+k');
  const commands = page.getByRole('dialog', { name: 'Workspace commands' });
  const search = commands.getByRole('searchbox', { name: 'Find workspace' });
  await expect(search).toBeFocused();
  await page.keyboard.type('quick start');
  await page.keyboard.press('Enter');
  await page.getByRole('combobox', { name: 'Saved recipe project' }).selectOption({ label: 'Aerial recipe acceptance' });
  await page.getByRole('button', { name: 'Resume guide' }).press('Enter');
  await expect(page.getByRole('heading', { name: 'Aerial Mapping' })).toBeVisible();
  await expect(page.getByText('2 imported', { exact: true })).toBeVisible();
  await expect(page.getByText('1 image with saved labels', { exact: true })).toBeVisible();
  console.log('Packaged workflow passed: guided recipe, keyboard labels, dataset checks, demo GeoAI, raster import, and restart.');
} finally {
  if (app) await app.close();
  await rm(profile, { recursive: true, force: true });
}
