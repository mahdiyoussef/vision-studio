import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { _electron as electron, expect } from '@playwright/test';

if (!process.argv[2]) throw new Error('Provide the packaged Vision Studio executable.');
const executable = resolve(process.argv[2]);
const profile = await mkdtemp(join(tmpdir(), 'visionstudio-ui-stress-'));
const imageCount = 160;
const saveIndices = Array.from({ length: 16 }, (_, index) => imageCount - 1 - index);
const pageErrors = [];
const env = { ...process.env, NO_ALBUMENTATIONS_UPDATE: '1' };
delete env.ELECTRON_RUN_AS_NODE;
let app;

function summarize(samples) {
  const ordered = [...samples].sort((a, b) => a - b);
  return {
    samples: ordered.length,
    p50_ms: Math.round(ordered[Math.ceil(ordered.length * 0.5) - 1]),
    p95_ms: Math.round(ordered[Math.ceil(ordered.length * 0.95) - 1]),
    max_ms: Math.round(ordered.at(-1)),
  };
}

async function launch() {
  app = await electron.launch({
    executablePath: executable, cwd: dirname(executable), env,
    args: [`--user-data-dir=${profile}`], chromiumSandbox: true, timeout: 30000,
  });
  expect(await app.evaluate(({ app }) => ({
    packaged: app.isPackaged, profile: app.getPath('userData'),
  }))).toEqual({ packaged: true, profile });
  const page = await app.firstWindow();
  page.on('pageerror', error => pageErrors.push(error.message));
  await page.context().route(/^https?:\/\/(?!127\.0\.0\.1[:/])/, route => route.abort());
  await expect(page.getByTestId('status-text')).toHaveText('Backend: Connected', { timeout: 30000 });
  return page;
}

function api(page, path, body) {
  return page.evaluate(async ({ path, body }) => {
    const response = await fetch(path, body === undefined ? {} : {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
    if (!response.ok) throw new Error(`${path}: ${response.status} ${await response.text()}`);
    return response.json();
  }, { path, body });
}

const filename = index => `stress-${String(index).padStart(3, '0')}.png`;
const navButton = (page, name) => page.getByRole('navigation', { name: 'Workspace' })
  .getByRole('button', { name, exact: true });
const library = page => page.getByRole('complementary', { name: 'Image library' });
const mediaButton = (page, index) => library(page).getByRole('button', { name: new RegExp(filename(index).replace('.', '\\.')) });

async function openLabeling(page) {
  await page.getByRole('button', { name: 'Open Workspace' }).press('Enter');
  await navButton(page, 'Labeling').press('Enter');
  await expect(library(page)).toBeVisible();
}

try {
  let page = await launch();
  const project = await api(page, '/projects', {
    name: 'UI stress project', task_type: 'detection', classes: [{ name: 'Square' }],
  });
  const root = `/projects/${project.id}`;
  await page.reload();
  await openLabeling(page);
  const pngs = await page.evaluate((count) => {
    const canvas = document.createElement('canvas');
    canvas.width = 320;
    canvas.height = 240;
    const context = canvas.getContext('2d');
    return Array.from({ length: count }, (_, index) => {
      context.fillStyle = `rgb(${index}, 60, 100)`;
      context.fillRect(0, 0, 320, 240);
      return canvas.toDataURL('image/png').split(',')[1];
    });
  }, imageCount);
  const files = pngs.map((png, index) => ({
    name: filename(index), mimeType: 'image/png', buffer: Buffer.from(png, 'base64'),
  }));

  const uploadStarted = performance.now();
  await page.getByTestId('input-media-upload').setInputFiles(files);
  await expect(library(page).getByText(`${imageCount} images`, { exact: true })).toBeVisible({ timeout: 60000 });
  await expect(library(page).getByRole('button', { name: /stress-\d{3}\.png/ })).toHaveCount(imageCount);
  const uploadMs = Math.round(performance.now() - uploadStarted);

  const job = await api(page, `${root}/training-runs`, {
    name: 'Job during UI stress', config_yaml: 'epochs: 160', demo_mode: true,
  });
  const jobPath = `/training-runs/${job.id}`;
  await expect.poll(async () => (await api(page, jobPath)).status).toBe('running');

  const stage = page.getByTestId('annotation-stage');
  const keyboardLabeling = page.getByRole('button', { name: 'Keyboard labeling' });
  await expect(stage).toHaveAttribute('data-image-ready', 'true');
  await keyboardLabeling.press('Enter');
  const crosshair = page.getByRole('group', { name: 'Image crosshair' });
  const saveMs = [];
  for (const index of saveIndices) {
    const item = mediaButton(page, index);
    await item.press('Enter');
    await expect(item).toHaveAttribute('aria-current', 'true');
    await expect(stage).toHaveAttribute('data-image-ready', 'true');
    await crosshair.focus();
    for (const key of ['Enter', 'Shift+ArrowRight', 'Shift+ArrowDown', 'Enter']) await crosshair.press(key);
    await page.getByRole('button', { name: 'Apply shape' }).press('Enter');
    const save = page.getByRole('button', { name: 'Save and next' });
    const started = performance.now();
    await expect(save).toBeEnabled();
    await save.press('Enter');
    await expect(item).not.toHaveAttribute('aria-current', 'true');
    await expect(item).toContainText('Labeled');
    await expect(crosshair).toBeFocused();
    saveMs.push(performance.now() - started);
  }

  const switchMs = [];
  for (let step = 0; step < 12; step++) {
    const started = performance.now();
    await navButton(page, 'Training').press('Enter');
    await expect(page.getByRole('heading', { name: 'Training', exact: true })).toBeVisible();
    await navButton(page, 'Labeling').press('Enter');
    await expect(library(page).getByText(`${imageCount} images`, { exact: true })).toBeVisible();
    switchMs.push(performance.now() - started);
  }
  await expect.poll(async () => (await api(page, jobPath)).status, { timeout: 60000 }).toBe('completed');

  await app.close();
  app = undefined;
  page = await launch();
  await openLabeling(page);
  await expect(library(page).getByText(`${imageCount} images`, { exact: true })).toBeVisible();
  const assets = await api(page, `${root}/media`);
  expect(assets.filter(asset => asset.annotation_status === 'completed')).toHaveLength(saveIndices.length);
  for (const index of saveIndices) {
    const asset = assets.find(row => row.filename === filename(index));
    const [annotation, extra] = await api(page, `/media/${asset.id}/annotations`);
    expect(annotation.bbox).toEqual({ x: 0, y: 0, w: 10, h: 10 });
    expect(extra).toBeUndefined();
  }
  const run = await api(page, jobPath);
  expect(run.metrics_history.map(metric => metric.epoch)).toEqual(Array.from({ length: 160 }, (_, index) => index + 1));
  expect(pageErrors).toEqual([]);
  console.log(JSON.stringify({
    images: imageCount, upload_ms: uploadMs, save_and_next: summarize(saveMs),
    training_labeling_switch: summarize(switchMs), persisted_annotations: saveIndices.length,
    demo_epochs: run.metrics_history.length, page_errors: pageErrors.length,
  }));
} finally {
  try {
    if (app) await app.close();
  } finally {
    await rm(profile, { recursive: true, force: true });
  }
}
