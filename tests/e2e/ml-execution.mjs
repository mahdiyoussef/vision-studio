import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium, expect } from '@playwright/test';
import { createServer } from 'vite';

const root = fileURLToPath(new URL('../../', import.meta.url));
const workspace = await mkdtemp(join(tmpdir(), 'visionstudio-ml-e2e-'));
let browser;
let renderer;
let backend;
let output = '';

try {
  renderer = await createServer({
    root: join(root, 'apps/frontend'),
    cacheDir: join(workspace, 'vite-cache'),
    server: { host: '127.0.0.1', port: 0, hmr: false },
  });
  await renderer.listen();
  const frontend = `http://127.0.0.1:${renderer.httpServer.address().port}`;
  backend = spawn(process.env.VISIONSTUDIO_PYTHON ?? join(root, '.venv/bin/python'), [
    '-m', 'uvicorn', 'apps.backend.src.main:app', '--host', '127.0.0.1', '--port', '0',
  ], {
    cwd: workspace,
    env: {
      ...process.env,
      PYTHONPATH: root,
      CORS_ORIGINS: frontend,
      DATABASE_URL: 'sqlite+aiosqlite:///./fixture.db',
      NO_ALBUMENTATIONS_UPDATE: '1',
      VISION_STUDIO_FORCE_SIM: '',
    },
    stdio: ['ignore', 'ignore', 'pipe'],
  });

  const endpoint = await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`API startup timed out:\n${output}`)), 15000);
    backend.stderr.on('data', (chunk) => {
      output += chunk;
      const address = output.match(/Uvicorn running on (http:\/\/127\.0\.0\.1:\d+)/)?.[1];
      if (address) {
        clearTimeout(timer);
        resolve(address);
      }
    });
    backend.once('exit', (code) => { clearTimeout(timer); reject(new Error(`API exited (${code}):\n${output}`)); });
    backend.once('error', (error) => { clearTimeout(timer); reject(error); });
  });

  const projectResponse = await fetch(`${endpoint}/projects`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name: 'ML execution QA', task_type: 'detection', classes: [{ name: 'Object' }] }),
  });
  expect(projectResponse.status).toBe(201);
  const project = await projectResponse.json();
  const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=', 'base64');
  const form = new FormData();
  form.append('files', new Blob([png], { type: 'image/png' }), 'fixture.png');
  const uploadResponse = await fetch(`${endpoint}/projects/${project.id}/media`, { method: 'POST', body: form });
  expect(uploadResponse.status).toBe(200);
  const [image] = (await uploadResponse.json()).media_assets;
  expect(image.filename).toBe('fixture.png');

  browser = await chromium.launch({ executablePath: process.env.VISIONSTUDIO_TEST_BROWSER_PATH });
  const page = await browser.newPage();
  page.setDefaultTimeout(15000);
  const pageErrors = [];
  page.on('pageerror', (error) => pageErrors.push(error.message));
  // Forward the renderer's configured API origin to the test-owned ephemeral server.
  await page.route(`${frontend}/api/**`, async (route) => {
    const url = new URL(route.request().url());
    await route.fulfill({ response: await route.fetch({ url: `${endpoint}${url.pathname.slice('/api'.length)}${url.search}` }) });
  });
  await page.goto(frontend);
  await page.getByRole('button', { name: 'Open Workspace' }).press('Enter');
  await page.getByTestId('input-media-upload').setInputFiles({
    name: 'broken-annotation-source.png', mimeType: 'image/png', buffer: Buffer.from('not an image'),
  });
  await expect(page.getByRole('alert')).toContainText('Uploaded 0 of 1 images.');
  await expect(page.getByRole('alert')).toContainText('Could not decode a supported image.');
  await page.getByRole('button', { name: 'Dismiss upload notice' }).press('Enter');
  await page.getByTestId('nav-item-inference').press('Enter');
  await page.getByRole('option', { name: 'fixture.png' }).waitFor({ state: 'attached' });
  await page.getByRole('combobox', { name: 'Stored image' }).press('ArrowDown');
  await expect(page.getByRole('combobox', { name: 'Stored image' })).toHaveValue(image.id);
  await page.getByRole('button', { name: 'Run on image' }).focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('alert')).toContainText('Only completed real training runs');

  await page.getByRole('checkbox', { name: 'Demo predictions' }).focus();
  await page.keyboard.press('Space');
  const rejectedUpload = page.waitForResponse((response) =>
    response.url().includes('/infer/image') && response.request().method() === 'POST');
  await page.getByLabel('Upload inference image').setInputFiles({
    name: 'unreadable.png', mimeType: 'image/png', buffer: Buffer.from('not an image'),
  });
  const rejected = await rejectedUpload;
  expect(rejected.status()).toBe(422);
  const { error } = await rejected.json();
  expect(error.code).toBe('validation_failed');
  expect(rejected.headers()['x-request-id']).toBe(error.request_id);
  await expect(page.getByRole('alert')).toContainText('Choose a readable JPEG, PNG, WebP, or BMP image.');

  await page.getByRole('button', { name: 'Run on image' }).focus();
  await page.keyboard.press('Enter');
  await expect(page.getByText(/Simulated predictions · Preview only/)).toBeVisible();
  await expect(page.getByRole('alert')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Send to labeling' })).toHaveCount(0);
  const annotations = await fetch(`${endpoint}/media/${image.id}/annotations`);
  expect(await annotations.json()).toEqual([]);
  expect(pageErrors).toEqual([]);
  console.log('Chromium and FastAPI passed corrupt labeling and inference uploads, real-model errors, and keyboard recovery.');
} finally {
  await browser?.close();
  await renderer?.close();
  if (backend && backend.exitCode === null && backend.pid) {
    const exited = once(backend, 'exit');
    backend.kill();
    const timer = setTimeout(() => backend.kill('SIGKILL'), 3000);
    try {
      await exited;
    } finally {
      clearTimeout(timer);
    }
  }
  await rm(workspace, { recursive: true, force: true });
}
