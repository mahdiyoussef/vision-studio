import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, resolve } from 'node:path';
import { _electron as electron, chromium, expect } from '@playwright/test';

const origin = process.env.VISIONSTUDIO_TEST_CVAT_URL;
const user = process.env.VISIONSTUDIO_TEST_CVAT_USERNAME;
const password = process.env.VISIONSTUDIO_TEST_CVAT_PASSWORD;
const desktopPath = process.env.VISIONSTUDIO_TEST_CVAT_DESKTOP;
if (!origin || !user || !password) throw new Error('Set the URL and credentials for a disposable patched CVAT test instance.');
let token = '';
let taskId;
let browser;
let desktop;
let profile;
const scoped = new URL(origin).origin;

async function request(path, { method = 'GET', json, form, expected = 200 } = {}) {
  const headers = { Accept: 'application/vnd.cvat+json' };
  if (token) headers.Authorization = token;
  if (json) headers['Content-Type'] = 'application/json';
  const response = await fetch(scoped + path, { method, headers, body: form ?? (json ? JSON.stringify(json) : undefined) });
  if (response.status !== expected) throw new Error(`${method} ${path} returned HTTP ${response.status}, expected ${expected}.`);
  return expected === 204 ? undefined : response.json();
}

try {
  const login = await request('/api/auth/login', { method: 'POST', json: { username: user, password } });
  token = `Token ${login.key}`;
  const pat = await request('/api/auth/access_tokens', {
    method: 'POST', expected: 201, json: { name: 'VisionStudio CVAT keyboard QA', read_only: false },
  });
  token = `Bearer ${pat.value}`;
  browser = await chromium.launch({ executablePath: process.env.VISIONSTUDIO_TEST_BROWSER_PATH });
  const page = await browser.newPage();
  page.setDefaultTimeout(30000);
  await page.context().route(/^https?:\/\//, async (route) => {
    if (new URL(route.request().url()).origin === scoped) await route.continue();
    else await route.abort();
  });
  const images = await page.evaluate(async () => {
    const canvas = document.createElement('canvas');
    canvas.width = 80;
    canvas.height = 60;
    const context = canvas.getContext('2d');
    const bytes = [];
    for (const color of ['#134e4a', '#4338ca']) {
      context.fillStyle = color;
      context.fillRect(0, 0, 80, 60);
      const blob = await new Promise((resolve) => canvas.toBlob(resolve));
      bytes.push(Array.from(new Uint8Array(await blob.arrayBuffer())));
    }
    return bytes;
  });
  const task = await request('/api/tasks', {
    method: 'POST', expected: 201, json: { name: 'Keyboard acceptance', labels: [{ name: 'Object' }] },
  });
  taskId = task.id;
  const form = new FormData();
  form.set('image_quality', '80');
  images.forEach((bytes, index) => form.set(`client_files[${index}]`, new Blob([Uint8Array.from(bytes)], { type: 'image/png' }), `fixture-${index}.png`));
  const upload = await request(`/api/tasks/${taskId}/data/`, { method: 'POST', expected: 202, form });
  await expect.poll(async () => (await request(`/api/requests/${upload.rq_id}`)).status, { timeout: 45000 }).toBe('finished');
  const jobs = await request(`/api/jobs?task_id=${taskId}`);
  const job = jobs.results[0];
  await page.goto(`${scoped}/auth/login`);
  await page.locator('#credential').fill(user);
  await page.locator('#password').fill(password);
  await page.getByRole('button', { name: 'Next', exact: true }).press('Enter');
  await page.waitForURL((url) => url.pathname !== '/auth/login');
  await page.goto(`${scoped}/tasks/${taskId}/jobs/${job.id}`);
  await page.locator('#cvat_canvas_content').waitFor({ state: 'attached' });
  const drawing = page.getByRole('button', { name: 'Keyboard drawing', exact: true });
  await drawing.press('Enter');
  await expect(drawing).toHaveAttribute('aria-expanded', 'true');
  const panel = page.getByRole('region', { name: 'Keyboard annotation' });
  const crosshair = panel.getByRole('group', { name: 'Image crosshair' });
  await crosshair.focus();
  for (const key of ['Shift+ArrowRight', 'Shift+ArrowDown', 'Enter', 'Shift+ArrowRight', 'Shift+ArrowDown', 'Enter']) {
    await page.keyboard.press(key);
  }
  await expect(crosshair).toContainText('Crosshair X 60, Y 50');
  const status = panel.getByRole('status');
  await panel.getByRole('button', { name: 'Apply annotation' }).press('Enter');
  await expect(status).toHaveText('Annotation applied. Save the frame to persist it.');
  await panel.getByRole('button', { name: 'Save and go to next frame' }).press('Enter');
  const fetchShapes = async () => (await request(`/api/tasks/${taskId}/annotations/`)).shapes;
  await expect.poll(fetchShapes, { timeout: 12000 }).toEqual([
    expect.objectContaining({ frame: 0, type: 'rectangle', points: [50, 40, 60, 50] }),
  ]);
  await expect(crosshair).toBeFocused();
  await panel.getByRole('combobox', { name: 'Shape', exact: true }).press('ArrowDown');
  await crosshair.focus();
  for (const key of ['Enter', 'Shift+ArrowRight', 'Enter', 'Shift+ArrowDown', 'Enter']) await page.keyboard.press(key);
  await panel.getByRole('button', { name: 'Apply annotation' }).press('Enter');
  await expect(status).toHaveText('Annotation applied. Save the frame to persist it.');
  await panel.getByRole('button', { name: 'Save frame', exact: true }).press('Enter');
  await expect.poll(fetchShapes, { timeout: 12000 }).toEqual(expect.arrayContaining([
    expect.objectContaining({ frame: 1, type: 'polygon', points: [40, 30, 50, 30, 50, 40] }),
  ]));
  if (desktopPath) {
    token = `Token ${login.key}`;
    const readToken = await request('/api/auth/access_tokens', {
      method: 'POST', expected: 201, json: { name: 'VisionStudio CVAT import QA', read_only: true },
    });
    token = `Bearer ${pat.value}`;
    profile = await mkdtemp(resolve(tmpdir(), 'visionstudio-cvat-desktop-'));
    const executable = resolve(desktopPath);
    desktop = await electron.launch({
      executablePath: executable, cwd: dirname(executable), args: [`--user-data-dir=${profile}`], chromiumSandbox: true,
    });
    const window = await desktop.firstWindow();
    window.setDefaultTimeout(15000);
    await expect(window.getByTestId('status-text')).toHaveText('Backend: Connected', { timeout: 20000 });
    const workspace = await window.evaluate(async (frames) => {
      const created = await fetch('/projects', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: 'CVAT keyboard round trip', task_type: 'detection', classes: [{ name: 'Object' }] }),
      });
      if (!created.ok) throw new Error(`Could not create workspace (${created.status}).`);
      const project = await created.json();
      const files = new FormData();
      frames.forEach((bytes, index) => files.append('files', new Blob([Uint8Array.from(bytes)], { type: 'image/png' }), `fixture-${index}.png`));
      const uploaded = await fetch(`/projects/${project.id}/media`, { method: 'POST', body: files });
      if (!uploaded.ok) throw new Error(`Could not upload fixture images (${uploaded.status}).`);
      return (await uploaded.json()).media_assets;
    }, images);
    await window.reload();
    await window.getByRole('button', { name: 'Open Workspace' }).press('Enter');
    await window.getByRole('button', { name: 'Settings', exact: true }).press('Enter');
    const connector = window.getByRole('region', { name: 'CVAT Community' });
    await connector.getByLabel('CVAT server').fill(scoped);
    await connector.getByLabel('Personal access token').fill(readToken.value);
    await connector.getByLabel('Task ID').fill(String(taskId));
    await connector.getByRole('button', { name: 'Connect or resume task' }).press('Enter');
    const select = connector.getByRole('combobox', { name: 'CVAT frame' });
    for (const [index, asset] of workspace.entries()) {
      if (index) await select.press('ArrowDown');
      const expected = index === 0 ? 'box' : 'polygon';
      await expect(connector.getByRole('combobox', { name: 'Workspace image' })).toHaveValue(asset.id);
      await connector.getByRole('button', { name: 'Preview frame import' }).press('Enter');
      await connector.getByRole('button', { name: 'Apply frame import' }).press('Enter');
      await expect(connector.getByText('CVAT annotations imported.')).toBeVisible();
      const rows = await window.evaluate(async (id) => (await fetch(`/media/${id}/annotations`)).json(), asset.id);
      expect(rows).toHaveLength(1);
      expect(rows[0].annotation_type).toBe(expected);
      expect(rows[0].bbox).toEqual(index === 0 ? { x: 50, y: 40, w: 10, h: 10 } : { x: 40, y: 30, w: 10, h: 10 });
      if (index) expect(rows[0].coordinates.points).toEqual([[40, 30], [50, 30], [50, 40]]);
      expect(rows[0].is_model_generated).toBe(false);
    }
    await window.reload();
    await window.getByRole('button', { name: 'Open Workspace' }).press('Enter');
    await window.getByRole('button', { name: 'Settings', exact: true }).press('Enter');
    const resumed = window.getByRole('region', { name: 'CVAT Community' });
    await expect(resumed.getByLabel('CVAT server')).toHaveValue(scoped);
    await expect(resumed.getByLabel('Task ID')).toHaveValue(String(taskId));
    await expect(resumed.getByLabel('Personal access token')).toHaveValue('');
    console.log('Packaged Electron imported the live CVAT box and polygon with matching geometry using keyboard controls.');
  }
  console.log('The deployed CVAT keyboard panel saved a box, advanced to the next frame, and saved a polygon using real key events.');
} finally {
  await desktop?.close();
  await browser?.close();
  if (taskId) await request(`/api/tasks/${taskId}`, { method: 'DELETE', expected: 204 });
  if (profile) await rm(profile, { recursive: true, force: true });
}
