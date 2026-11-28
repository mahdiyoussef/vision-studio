import { mkdtemp, readFile, rm, stat } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { _electron as electron, expect } from '@playwright/test';

if (!process.argv[2]) throw new Error('Provide the packaged Vision Studio executable.');
const executable = resolve(process.argv[2]);
const profile = await mkdtemp(join(tmpdir(), 'visionstudio-geoai-qa-'));
const externalRequests = [];
const rendererErrors = [];
let app;

async function launch() {
  app = await electron.launch({
    executablePath: executable,
    cwd: dirname(executable),
    args: [`--user-data-dir=${profile}`],
    chromiumSandbox: process.env.VISIONSTUDIO_TEST_NO_SANDBOX !== '1',
    timeout: 15000,
  });
  const page = await app.firstWindow();
  page.on('pageerror', (error) => rendererErrors.push(error.message));
  await page.context().route(/^https?:\/\/(?!127\.0\.0\.1[:/])/, (route) => {
    externalRequests.push(route.request().url());
    return route.abort();
  });
  await expect(page.getByTestId('status-text')).toHaveText('Backend: Connected', { timeout: 15000 });
  return page;
}

async function seed(page) {
  await page.evaluate(async () => {
    async function request(path, options) {
      const response = await fetch(path, options);
      if (!response.ok) throw new Error(await response.text());
      return response;
    }
    const json = (value) => ({
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(value),
    });
    const project = await request('/projects', json({
      name: 'North-up fixture', task_type: 'detection', classes: [{ name: 'Landmark' }],
    })).then((response) => response.json());
    const canvas = document.createElement('canvas');
    canvas.width = 400;
    canvas.height = 300;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#b19a72';
    ctx.fillRect(0, 0, 400, 300);
    ctx.fillStyle = '#45554c';
    ctx.fillRect(100, 75, 200, 150);
    const bytes = await new Promise((resolve) => canvas.toBlob(resolve, 'image/png'));
    const files = new FormData();
    files.append('files', bytes, 'north-up.png');
    files.append('files', bytes, 'unplaced.png');
    const { media_assets: [image] } = await request(`/projects/${project.id}/media`, {
      method: 'POST', body: files,
    }).then((response) => response.json());
    const path = `/media/${image.id}/annotations`;
    const response = await request(path);
    const shapes = [
      { annotation_type: 'point', coordinates: { points: [[100, 75]] }, bbox: { x: 100, y: 75, w: 0, h: 0 } },
      { annotation_type: 'line', coordinates: { points: [[100, 75], [300, 225]] }, bbox: { x: 100, y: 75, w: 200, h: 150 } },
      { annotation_type: 'polygon', coordinates: { points: [[100, 75], [300, 75], [300, 225]] }, bbox: { x: 100, y: 75, w: 200, h: 150 } },
    ];
    const options = json(shapes.map((shape) => ({ ...shape, project_class_id: project.classes[0].id })));
    options.headers['If-Match'] = response.headers.get('ETag');
    await request(path, options);
  });
}

async function openMap(page) {
  await page.getByRole('button', { name: 'Open Workspace' }).press('Enter');
  await page.getByRole('button', { name: 'GeoAI map' }).press('Enter');
  await expect(page.getByRole('heading', { name: 'GeoAI map' })).toBeVisible();
  return page.getByRole('region', { name: 'GeoAI map' });
}

try {
  let page = await launch();
  await page.getByRole('button', { name: 'GeoAI map' }).press('Enter');
  await expect(page.getByRole('region', { name: 'GeoAI map' }).locator('.leaflet-land-pane path').first()).toBeVisible();
  await page.getByRole('button', { name: 'Open projects' }).press('Enter');
  await seed(page);
  await page.reload();
  let map = await openMap(page);
  await page.getByRole('combobox', { name: 'Project image' }).selectOption({ label: 'north-up.png' });
  const save = page.getByRole('button', { name: 'Save placement' });
  await page.getByRole('spinbutton', { name: 'west', exact: true }).fill('-7.5');
  await page.getByRole('spinbutton', { name: 'south', exact: true }).fill('33.5');
  await page.getByRole('spinbutton', { name: 'east', exact: true }).fill('-8');
  await page.getByRole('spinbutton', { name: 'north', exact: true }).fill('34');
  await save.press('Enter');
  await expect(page.getByRole('alert')).toContainText('West must be less than east');
  await expect(map.locator('img.leaflet-image-layer')).toHaveCount(0);
  await page.getByRole('spinbutton', { name: 'east', exact: true }).fill('-7');
  await save.press('Enter');
  await expect(page.getByText('Image placement saved.')).toBeVisible();
  await expect(save).toBeFocused();
  await expect.poll(() => map.locator('img.leaflet-image-layer').evaluate((image) => image.naturalWidth)).toBe(400);
  await expect(map.locator('path[stroke="#76e0c2"]')).toHaveCount(3);
  const labels = page.getByRole('checkbox', { name: /Saved labels/ });
  await labels.press('Space');
  await expect(map.locator('path[stroke="#76e0c2"]')).toHaveCount(0);
  await labels.press('Space');
  await expect(map.locator('path[stroke="#76e0c2"]')).toHaveCount(3);
  await map.focus();
  const before = await map.locator('.leaflet-map-pane').evaluate((element) => element.style.transform);
  await page.keyboard.press('ArrowRight');
  await expect.poll(() => map.locator('.leaflet-map-pane').evaluate((element) => element.style.transform)).not.toBe(before);
  await page.getByRole('button', { name: 'Fit selected image' }).press('Enter');
  const width = await map.locator('img.leaflet-image-layer').evaluate((image) => image.width);
  await map.focus();
  await page.keyboard.press('Equal');
  await expect.poll(() => map.locator('img.leaflet-image-layer').evaluate((image) => image.width)).toBeGreaterThan(width);
  await page.getByRole('combobox', { name: 'Detector' }).selectOption('demo');
  await page.getByRole('button', { name: 'Run detector' }).press('Enter');
  await expect(page.getByText(/Demo · [1-9][0-9]* mapped detections/)).toBeVisible();
  expect(await map.locator('path[stroke="#ffd084"]').count()).toBeGreaterThan(0);
  await page.locator('summary').press('Enter');
  await expect(page.getByText('Saved label · Landmark · point', { exact: true })).toBeVisible();
  const destination = join(profile, 'north-up.geojson');
  await app.evaluate(({ BrowserWindow }, path) => {
    const session = BrowserWindow.getAllWindows()[0].webContents.session;
    session.once('will-download', (_event, item) => {
      if (item.getFilename() === 'north-up.geojson') item.setSavePath(path);
    });
  }, destination);
  await page.getByRole('button', { name: 'Export GeoJSON' }).press('Enter');
  await expect.poll(async () => (await stat(destination).catch(() => null))?.size ?? 0).toBeGreaterThan(0);
  const exported = JSON.parse(await readFile(destination, 'utf8'));
  expect(exported.bbox).toEqual([-7.5, 33.5, -7, 34]);
  expect(exported.features.find((feature) => feature.geometry.type === 'Point').geometry.coordinates).toEqual([-7.375, 33.875]);
  expect(exported.features.some((feature) => feature.properties.execution_mode === 'demo')).toBe(true);

  const select = page.getByRole('combobox', { name: 'Project image' });
  await select.focus();
  await select.selectOption({ label: 'unplaced.png' });
  await expect(select).toBeFocused();
  await expect(map.locator('img.leaflet-image-layer')).toHaveCount(0);
  await app.close();
  app = undefined;
  page = await launch();
  map = await openMap(page);
  await expect(page.getByRole('spinbutton', { name: 'west', exact: true })).toHaveValue('-7.5');
  await expect(map.locator('img.leaflet-image-layer')).toBeVisible();
  await page.getByRole('button', { name: 'Remove placement' }).press('Enter');
  await expect(page.getByText('Image placement removed.')).toBeVisible();
  await expect(map.locator('img.leaflet-image-layer')).toHaveCount(0);
  expect(externalRequests).toEqual([]);
  expect(rendererErrors).toEqual([]);
  console.log('Packaged GeoAI map passed: offline basemap, validation, overlays, keyboard navigation, inference, export, persistence and removal.');
} finally {
  if (app) await app.close();
  await rm(profile, { recursive: true, force: true });
}
