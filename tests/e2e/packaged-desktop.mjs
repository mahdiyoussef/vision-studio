import { execFileSync } from 'node:child_process';
import { copyFile, mkdir, mkdtemp, readFile, readdir, rename, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, isAbsolute, join, resolve } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { _electron as electron, expect } from '@playwright/test';

const executable = process.argv[2] ? resolve(process.argv[2]) : '';
if (!executable || !isAbsolute(executable)) {
  throw new Error('Provide the packaged Vision Studio executable as the first argument.');
}
const temporary = await mkdtemp(join(tmpdir(), 'visionstudio-packaged-qa-'));
const profile = join(temporary, 'app data');
const catalog = join(profile, 'vision_studio.db');
await mkdir(profile);
let desktop;
const externalRequests = [];

function sql(statement) {
  const db = new DatabaseSync(catalog);
  try { db.exec(statement); } finally { db.close(); }
}

async function launch({ expectedProfile = profile, configHome } = {}) {
  const args = configHome ? [] : [`--user-data-dir=${profile}`];
  const sandbox = process.env.VISIONSTUDIO_TEST_NO_SANDBOX !== '1';
  desktop = await electron.launch({
    executablePath: executable,
    args,
    chromiumSandbox: sandbox,
    cwd: dirname(executable),
    env: { ...process.env, PATH: temporary, PYTHONHOME: temporary, PYTHONPATH: temporary,
      ...(configHome ? { XDG_CONFIG_HOME: configHome } : {}) },
    timeout: 15000,
  });
  const launchSettings = await desktop.evaluate(({ app }) => ({
    packaged: app.isPackaged,
    name: app.getName(),
    profile: app.getPath('userData'),
    sandboxDisabled: app.commandLine.hasSwitch('no-sandbox'),
  }));
  expect(launchSettings).toEqual({
    packaged: true, name: 'Vision Studio', profile: expectedProfile, sandboxDisabled: !sandbox,
  });
  const window = await desktop.firstWindow({ timeout: 15000 });
  window.setDefaultTimeout(10000);
  await window.context().route(/^https?:\/\/(?!127\.0\.0\.1[:/])/, async (route) => {
    externalRequests.push(route.request().url());
    await route.abort();
  });
  return window;
}

async function expectOnline(window) {
  await expect(window.getByTestId('status-text')).toHaveText('Backend: Connected', { timeout: 15000 });
  await expect(window).toHaveTitle('Vision Studio');
  await expect(window.getByText('Vision Studio', { exact: true })).toBeVisible();
  const fonts = await window.evaluate(async () => {
    await document.fonts.ready;
    return Array.from(document.fonts).filter((font) => font.status === 'loaded').map((font) => font.family);
  });
  expect(fonts).toEqual(expect.arrayContaining(['IBM Plex Sans', 'IBM Plex Mono']));
  const origin = new URL(window.url()).origin;
  expect(origin).toMatch(/^http:\/\/127\.0\.0\.1:\d+$/);
  expect(new URL(origin).port).not.toBe('8000');
  const denied = await fetch(`${origin}/health`);
  expect(denied.status).toBe(403);
  const { error } = await denied.json();
  expect(error).toMatchObject({ code: 'access_denied', request_id: denied.headers.get('X-Request-ID') });
  return origin;
}

async function close() {
  if (!desktop) return;
  const app = desktop;
  desktop = undefined;
  await app.close();
}

function startTraining(window, projectId, name, epochs) {
  return window.evaluate(async ({ projectId, name, epochs }) => {
    const response = await fetch(`/projects/${projectId}/training-runs`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, config_yaml: `epochs: ${epochs}`, demo_mode: true }),
    });
    if (!response.ok) throw new Error(await response.text());
    const run = await response.json();
    return new Promise((resolve, reject) => {
      const url = new URL(`/ws/training-runs/${run.id}`, location.href);
      url.protocol = 'ws:';
      const socket = new WebSocket(url);
      const timeout = setTimeout(() => { socket.close(); reject(new Error('No metric received')); }, 5000);
      socket.onmessage = ({ data }) => {
        const event = JSON.parse(data);
        if (event.type === 'metric' && Number.isInteger(event.cursor)) {
          clearTimeout(timeout);
          socket.close();
          resolve({ id: run.id, epoch: event.data.epoch, cursor: event.cursor });
        }
      };
      socket.onerror = () => { clearTimeout(timeout); reject(new Error('Training WebSocket could not connect')); };
    });
  }, { projectId, name, epochs });
}

async function importFixture(window, kind, color) {
  const directory = join(temporary, `${kind}-images`);
  await mkdir(directory);
  const images = await window.evaluate((color) => {
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 32;
    const context = canvas.getContext('2d');
    return Array.from({ length: 9 }, (_, index) => {
      context.fillStyle = `rgb(${color}, ${index}, 55)`;
      context.fillRect(0, 0, 32, 32);
      return canvas.toDataURL().split(',')[1];
    });
  }, color);
  for (const [index, content] of [...images, images[0]].entries()) {
    await writeFile(join(directory, `${kind}-${index}.png`), Buffer.from(content, 'base64'));
  }
  if (kind === 'folder') return directory;
  const archive = join(temporary, 'import.zip');
  const python = process.env.VISIONSTUDIO_PYTHON ?? (process.platform === 'win32' ? 'python' : 'python3');
  execFileSync(python, ['-m', 'zipfile', '-c', archive, directory]);
  return archive;
}

async function importSessions(window, projectId) {
  return window.evaluate(async (id) => {
    const response = await fetch(`/projects/${id}/imports`);
    if (!response.ok) throw new Error(await response.text());
    return response.json();
  }, projectId);
}

async function verifyImportRecovery(window, projectId, kind, fixture) {
  const openImport = () => window.getByRole('button', { name: 'Import folder or ZIP' }).press('Enter');
  const dialog = () => window.getByRole('dialog', { name: 'Import dataset images' });
  await openImport();
  const choose = dialog().getByRole('button', { name: kind === 'folder' ? 'Choose folder' : 'Choose ZIP' });
  const [chooser] = await Promise.all([window.waitForEvent('filechooser'), choose.press('Enter')]);
  await chooser.setFiles(fixture);
  await expect(dialog().getByRole('status').filter({ hasText: '9 ready · 0 imported' })).toBeVisible();
  const [preview] = await importSessions(window, projectId);
  expect(preview.receipt.kind).toBe(kind);
  expect(preview.entries.filter(row => row.status === 'duplicate')).toHaveLength(1);

  // Hold delivery of the first real, committed batch response so the renderer cannot start another batch.
  const applyPath = `/projects/${projectId}/imports/${preview.id}/apply`;
  await window.evaluate((path) => {
    const request = window.fetch.bind(window);
    window.fetch = async (input, options) => {
      const response = await request(input, options);
      if (String(input).endsWith(path) && options?.method === 'POST') {
        await new Promise(release => { window.releaseImportBatch = release; });
      }
      return response;
    };
  }, applyPath);
  await dialog().getByRole('button', { name: 'Import remaining files' }).press('Enter');
  await expect.poll(() => window.evaluate(() => typeof window.releaseImportBatch)).toBe('function');
  await expect.poll(async () => (await importSessions(window, projectId)).find(row => row.id === preview.id).remaining).toBe(1);
  const committed = (await importSessions(window, projectId)).find(row => row.id === preview.id);
  expect(committed.entries.filter(row => row.status === 'imported')).toHaveLength(8);
  if (kind === 'folder') {
    await dialog().getByRole('button', { name: 'Pause after current batch' }).press('Enter');
    await window.evaluate(() => window.releaseImportBatch());
    await expect(dialog().getByRole('status')).toContainText('1 ready · 8 imported');
  }
  await close();
  window = await launch();
  await expectOnline(window);
  await window.getByRole('button', { name: 'Open Workspace' }).press('Enter');
  await window.getByRole('navigation', { name: 'Workspace' }).getByRole('button', { name: 'Labeling' }).press('Enter');
  await openImport();
  const saved = dialog().getByRole('combobox', { name: 'Saved import' });
  await saved.press('Home');
  await saved.press('ArrowDown');
  await expect(saved).toHaveValue(preview.id);
  await expect(dialog().getByRole('status')).toContainText('1 ready · 8 imported');
  await dialog().getByRole('button', { name: 'Import remaining files' }).press('Enter');
  await expect(dialog().getByRole('status')).toContainText('0 ready · 9 imported');
  const completed = (await importSessions(window, projectId)).find(row => row.id === preview.id);
  const projectFiles = await window.evaluate(async (id) => {
    const response = await fetch(`/projects/${id}/media`);
    if (!response.ok) throw new Error(await response.text());
    return response.json();
  }, projectId);
  const imported = completed.entries.filter(row => row.status === 'imported');
  expect(completed.entries.filter(row => row.status === 'duplicate')).toHaveLength(1);
  expect(imported.map(row => row.media_id).sort())
    .toEqual(projectFiles.filter(row => row.filename.startsWith(`${kind}-`)).map(row => row.id).sort());
  expect(imported).toEqual(expect.arrayContaining(committed.entries.filter(row => row.status === 'imported')));
  await dialog().press('Escape');
  return window;
}

try {
  // A future catalog should produce an actionable error and leave the database in place.
  sql('PRAGMA user_version=999');
  let window = await launch();
  await expect(window.getByRole('status')).toContainText('newer version');
  const retry = window.getByRole('button', { name: 'Retry startup' });
  await expect(retry).toBeFocused();
  await rename(catalog, join(temporary, 'future.db'));
  await window.keyboard.press('Enter');
  const firstOrigin = await expectOnline(window);
  await window.getByRole('button', { name: 'Start guided setup' }).press('Enter');
  const wizard = window.getByRole('dialog', { name: 'Create New CV Project' });
  await expect(wizard.getByRole('textbox', { name: 'Project Name *' })).toBeFocused();
  await window.keyboard.type('Packaged workspace');
  await wizard.getByRole('button', { name: 'Next' }).press('Enter');
  const detectionTask = wizard.getByRole('button', { name: /Object Detection/ });
  await expect(detectionTask).toBeFocused();
  await window.keyboard.press('Space');
  await expect(detectionTask).toHaveAttribute('aria-pressed', 'true');
  await wizard.getByRole('button', { name: 'Next' }).press('Enter');
  await wizard.getByRole('button', { name: 'Create Project', exact: true }).press('Enter');
  await expect(window.getByRole('heading', { name: 'Object Detection', exact: true })).toBeVisible();
  await expect(window.getByText('0 imported', { exact: true })).toBeVisible();
  await window.getByRole('button', { name: 'Settings', exact: true }).press('Enter');
  const runtimeSettings = window.getByRole('region', { name: 'Backend runtime' });
  await expect(runtimeSettings.getByText('Python', { exact: true })).toBeVisible();
  const device = runtimeSettings.getByRole('combobox', { name: 'Default training device' });
  await expect(device).toHaveValue('auto');
  await device.press('ArrowDown');
  await expect(device).toHaveValue('cpu');
  await runtimeSettings.getByRole('button', { name: 'Save device preference' }).press('Enter');
  await expect(window.getByText('Training device saved.', { exact: true })).toBeVisible();
  const result = await window.evaluate(async () => {
    const response = await fetch('/projects');
    const [project] = await response.json();
    return { status: response.status, project };
  });
  expect(result.status).toBe(200);
  expect(result.project.name).toBe('Packaged workspace');
  const upload = await window.evaluate(async (projectId) => {
    const canvas = document.createElement('canvas');
    canvas.width = 80;
    canvas.height = 60;
    const context = canvas.getContext('2d');
    context.fillStyle = '#312e81';
    context.fillRect(0, 0, 80, 60);
    const png = await new Promise((resolve) => canvas.toBlob(resolve));
    const body = new FormData();
    body.append('files', png, 'packaged.png');
    context.fillStyle = '#0e7490';
    context.fillRect(0, 0, 80, 60);
    body.append('files', await new Promise((resolve) => canvas.toBlob(resolve)), 'second.png');
    const response = await fetch(`/projects/${projectId}/media`, { method: 'POST', body });
    return { status: response.status, media: (await response.json()).media_assets };
  }, result.project.id);
  expect(upload.status).toBe(200);
  expect(upload.media).toHaveLength(2);
  const bytes = await window.evaluate(async (mediaId) => {
    const response = await fetch(`/media/${mediaId}/file`);
    return { status: response.status, size: (await response.arrayBuffer()).byteLength };
  }, upload.media[0].id);
  expect(bytes.status).toBe(200);
  expect(bytes.size).toBeGreaterThan(0);
  await window.reload();
  await expect(window.getByText('Packaged workspace', { exact: true })).toBeVisible();

  // Verify desktop request authorization also reaches the training WebSocket.
  const smoke = await startTraining(window, result.project.id, 'Desktop smoke run', 5);
  expect(smoke.epoch).toBeGreaterThan(0);
  // Exercise actual browser key events from the workspace through drawing.
  await window.getByRole('button', { name: 'Open Workspace' }).press('Enter');
  const guide = window.getByRole('button', { name: 'Quick start', exact: true });
  await guide.press('Enter');
  await expect(window.getByRole('heading', { name: 'Object Detection', exact: true })).toBeVisible();
  await expect(window.getByText('2 imported', { exact: true })).toBeVisible();
  await window.getByRole('button', { name: 'Open image import' }).press('Enter');
  await expect(window.getByRole('button', { name: 'Upload images' })).toBeVisible();
  await guide.press('Enter');
  await window.getByRole('button', { name: 'Open training', exact: true }).press('Enter');
  await expect(window.getByTestId('nav-item-training')).toHaveAttribute('aria-current', 'page');
  await guide.press('Enter');
  await window.getByRole('button', { name: 'Open inference', exact: true }).press('Enter');
  await expect(window.getByRole('button', { name: 'Run on image' })).toBeVisible();
  await guide.press('Enter');
  await window.getByRole('button', { name: 'Open labeling tools' }).press('Enter');
  const keyboardButton = window.getByRole('button', { name: 'Keyboard labeling' });
  await expect(keyboardButton).toBeEnabled();
  const firstMediaId = (await window.locator('[aria-current=true][data-testid^="media-thumb-"]').getAttribute('data-testid')).slice(12);
  const backupFile = join(profile, 'annotation-drafts', `${firstMediaId}.json`);
  await keyboardButton.press('Enter');
  let crosshair = window.getByRole('group', { name: 'Image crosshair' });
  await expect(crosshair).toBeFocused();
  for (const key of ['Shift+ArrowRight', 'Shift+ArrowDown', 'Enter', 'Shift+ArrowRight', 'Shift+ArrowRight', 'Shift+ArrowDown', 'Enter']) {
    await window.keyboard.press(key);
  }
  await expect(window.getByRole('button', { name: 'Save and next' })).toBeDisabled();
  await window.getByRole('button', { name: 'Apply shape' }).press('Enter');
  await expect(crosshair).toBeFocused();
  await window.keyboard.press('Control+z');
  await expect(window.getByRole('combobox', { name: 'Annotation', exact: true }).locator('option')).toHaveCount(1);
  await window.keyboard.press('Control+Shift+z');
  await expect(window.getByRole('combobox', { name: 'Annotation', exact: true }).locator('option')).toHaveCount(2);
  await expect.poll(async () => {
    try { return JSON.parse(await readFile(backupFile, 'utf8')).annotations[0].bbox; }
    catch { return null; }
  }).toEqual({ x: 10, y: 10, w: 20, h: 10 });
  await window.keyboard.press('Control+k');
  const commands = window.getByRole('dialog', { name: 'Labeling commands' });
  const search = commands.getByRole('searchbox', { name: 'Find a command' });
  await expect(search).toBeFocused();
  await window.keyboard.type('undo');
  await expect(commands.getByRole('button', { name: /Undo/ })).toBeVisible();
  await expect(commands.getByRole('button', { name: /Save annotations/ })).toHaveCount(0);
  await window.keyboard.press('Escape');
  await expect(crosshair).toBeFocused();
  await window.keyboard.press('Control+k');
  await commands.getByRole('button', { name: 'Configure shortcuts' }).press('Enter');
  const saveShortcut = commands.getByRole('textbox', { name: 'Save annotations' });
  await saveShortcut.press('Control+z');
  await expect(commands.getByRole('alert')).toContainText('assigned to Undo');
  await saveShortcut.press('Control+g');
  await commands.getByRole('button', { name: 'Save shortcuts' }).press('Enter');
  await expect(search).toBeFocused();
  await window.keyboard.press('Escape');
  await expect(crosshair).toBeFocused();
  const savedShortcuts = JSON.parse(await readFile(join(profile, 'labeling-shortcuts.json'), 'utf8'));
  expect(savedShortcuts.save).toBe('mod+g');

  const savedAnnotations = (window, mediaId) => window.evaluate(async (id) => {
    const response = await fetch(`/media/${id}/annotations`);
    return response.json();
  }, mediaId);
  expect(await savedAnnotations(window, firstMediaId)).toEqual([]);
  const interrupted = await startTraining(window, result.project.id, 'Recover after restart', 100);
  await close();
  await expect.poll(async () => {
    try { await fetch(firstOrigin, { signal: AbortSignal.timeout(300) }); return true; }
    catch { return false; }
  }).toBe(false);

  // Reopen a populated profile as a legacy catalog and verify backup plus preserved data.
  sql('ALTER TABLE training_runs DROP COLUMN lease_expires_at; PRAGMA user_version=2');
  window = await launch();
  await expectOnline(window);
  await expect(window.getByText('Packaged workspace', { exact: true })).toBeVisible();
  await expect(window.getByText('2 images', { exact: true })).toBeVisible();
  await window.getByRole('button', { name: 'Open Workspace' }).press('Enter');
  const replay = await window.evaluate(({ id, cursor }) => new Promise((resolve, reject) => {
    const url = new URL(`/ws/training-runs/${id}?after=${cursor}`, location.href);
    url.protocol = 'ws:';
    const socket = new WebSocket(url);
    const timeout = setTimeout(() => { socket.close(); reject(new Error('Job replay timed out')); }, 10000);
    const intervening = [];
    socket.onmessage = ({ data }) => {
      const event = JSON.parse(data);
      intervening.push(event);
      if (event.type === 'metric' && event.attempt === 2) {
        clearTimeout(timeout);
        socket.close();
        resolve(intervening);
      }
    };
    socket.onerror = () => { clearTimeout(timeout); reject(new Error('Job replay could not connect')); };
  }), interrupted);
  expect(replay.every((event) => event.cursor > interrupted.cursor)).toBe(true);
  expect(replay).toEqual(expect.arrayContaining([
    expect.objectContaining({ status: 'queued', attempt: 1 }),
    expect.objectContaining({ status: 'running', attempt: 2, reset_metrics: true }),
    expect.objectContaining({ type: 'metric', attempt: 2, data: expect.objectContaining({ epoch: 1 }) }),
  ]));
  await window.getByTestId('nav-item-training').press('Enter');
  await expect(window.getByTestId(`run-history-row-${interrupted.id}`)).toHaveAttribute('aria-pressed', 'true');
  await expect(window.getByText(/Live training progress · Attempt 2/)).toBeVisible();
  await window.getByRole('button', { name: 'Cancel Job' }).press('Enter');
  await expect(window.getByTestId(`run-history-row-${interrupted.id}`)).toContainText('Cancelled');
  await window.getByTestId('nav-item-labeling').press('Enter');
  await expect(window.getByText('Recovered your annotation draft.')).toBeVisible();
  crosshair = window.getByRole('group', { name: 'Image crosshair' });
  await window.getByRole('button', { name: 'Keyboard labeling' }).press('Enter');
  const existing = window.getByRole('combobox', { name: 'Annotation', exact: true });
  await existing.press('ArrowDown');
  const x = window.getByRole('spinbutton', { name: 'X coordinate' });
  await x.press('Control+a');
  await window.keyboard.type('12');
  await window.getByRole('button', { name: 'Move point', exact: true }).press('Enter');
  await window.getByRole('button', { name: 'Apply shape' }).press('Enter');
  await window.getByRole('button', { name: 'Save and next' }).press('Enter');
  await expect(window.getByTestId(`media-thumb-${firstMediaId}`)).not.toHaveAttribute('aria-current', 'true');
  await expect(crosshair).toBeFocused();
  const [box] = await savedAnnotations(window, firstMediaId);
  expect(box.bbox).toEqual({ x: 12, y: 10, w: 18, h: 10 });
  await expect.poll(() => readFile(backupFile, 'utf8').catch(() => null)).toBeNull();

  const secondId = upload.media.find((media) => media.id !== firstMediaId).id;
  await window.getByRole('combobox', { name: 'Shape' }).press('ArrowDown');
  await crosshair.focus();
  for (const key of ['Enter', 'Shift+ArrowRight', 'Enter', 'Shift+ArrowDown', 'Enter']) await window.keyboard.press(key);
  await window.getByRole('button', { name: 'Apply shape' }).press('Enter');
  await window.keyboard.press('Control+g');
  await expect(window.getByText('Annotations saved.', { exact: true })).toBeVisible();
  const [polygon] = await savedAnnotations(window, secondId);
  expect(polygon.coordinates).toEqual({ points: [[0, 0], [10, 0], [10, 10]] });
  expect(polygon.area).toBe(50);

  // A conflicting writer must leave the local edit recoverable and the remote edit intact.
  await existing.press('ArrowDown');
  await crosshair.press('ArrowDown');
  await window.keyboard.press('Enter');
  await window.getByRole('button', { name: 'Apply shape' }).press('Enter');
  const remoteSave = await window.evaluate(async ({ mediaId, polygon }) => {
    const save = (annotation) => fetch(`/media/${mediaId}/annotations`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify([annotation]),
    });
    const rejected = await save(polygon);
    const { error } = await rejected.json();
    const { id, project_class_id, annotation_type, coordinates, bbox } = polygon;
    const response = await save({ id, project_class_id, annotation_type, coordinates, bbox, is_model_generated: true });
    return { rejected: rejected.status, error, requestId: rejected.headers.get('X-Request-ID'), saved: response.status };
  }, { mediaId: secondId, polygon });
  expect(remoteSave).toMatchObject({
    rejected: 422, error: { code: 'validation_failed', request_id: remoteSave.requestId }, saved: 200,
  });
  expect(remoteSave.error.issues).toContainEqual(expect.objectContaining({ loc: ['body', 0, 'media_id'] }));
  await window.keyboard.press('Control+g');
  await expect(window.getByRole('alert')).toContainText('Your draft is still open.');
  expect((await savedAnnotations(window, secondId))[0].is_model_generated).toBe(true);
  await window.getByRole('button', { name: 'Discard draft and reload' }).press('Enter');
  await expect(window.getByText('Loaded the saved annotations.')).toBeVisible();

  const snapshotCount = () => window.evaluate(async (projectId) => {
    const response = await fetch(`/projects/${projectId}/dataset-versions`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ train_ratio: 0.8 }),
    });
    if (!response.ok) throw new Error(await response.text());
    return (await response.json()).image_count;
  }, result.project.id);
  expect(await snapshotCount()).toBe(1);
  await window.getByRole('button', { name: 'Review queue', exact: true }).press('Enter');
  const review = window.getByRole('complementary', { name: 'Annotation review queue' });
  await expect(review.getByText('No review decisions yet.')).toBeVisible();
  await expect(review.getByRole('button', { name: 'Approve image' })).toBeDisabled();
  await review.getByRole('textbox', { name: 'Reviewer name' }).focus();
  await window.keyboard.type('Packaged QA');
  await review.getByRole('textbox', { name: 'Review notes' }).focus();
  await window.keyboard.type('Check the first vertex');
  await review.getByRole('button', { name: 'Request changes' }).press('Enter');
  await expect(review.getByText('Changes requested · Packaged QA')).toBeVisible();
  expect(await snapshotCount()).toBe(1);
  await review.getByRole('button', { name: 'Approve image' }).press('Enter');
  await expect(review.getByText('Approved · Packaged QA')).toBeVisible();
  expect(await snapshotCount()).toBe(2);
  const frozen = await window.evaluate(async (projectId) => {
    const versions = await (await fetch(`/projects/${projectId}/dataset-versions`)).json();
    const response = await fetch(`/dataset-versions/${versions[0].id}/manifest`);
    return (await response.json()).manifest;
  }, result.project.id);
  expect(frozen).toMatchObject({ format: 'visionstudio.frozen-dataset.v2', holdout_ratio: 0 });
  expect(frozen.images.map((image) => image.split).sort()).toEqual(['train', 'val']);
  expect(frozen.images.every((image) => /^[0-9a-f]{64}$/.test(image.sha256))).toBe(true);
  const backupDir = join(profile, 'catalog-backups');
  const backups = (await readdir(backupDir)).filter((name) => name.endsWith('.sqlite'));
  expect(backups).toHaveLength(1);
  const upgraded = new DatabaseSync(catalog, { readOnly: true });
  const backup = new DatabaseSync(join(backupDir, backups[0]), { readOnly: true });
  try {
    expect(upgraded.prepare('SELECT execution_mode, status, attempt FROM training_runs WHERE id = ?').get(interrupted.id))
      .toEqual({ execution_mode: 'demo', status: 'cancelled', attempt: 2 });
    expect(backup.prepare('PRAGMA table_info(training_runs)').all().map(({ name }) => name)).not.toContain('lease_expires_at');
    expect(upgraded.prepare("SELECT name FROM sqlite_schema WHERE name IN ('model_evaluations', 'model_stage_changes') ORDER BY name").all().map(({ name }) => name))
      .toEqual(['model_evaluations', 'model_stage_changes']);
  } finally {
    upgraded.close();
    backup.close();
  }
  await window.getByRole('button', { name: 'Settings', exact: true }).press('Enter');
  await expect(window.getByRole('combobox', { name: 'Default training device' })).toHaveValue('cpu');

  await window.getByTestId('nav-item-labeling').press('Enter');
  await window.getByRole('button', { name: 'Import COCO annotations' }).press('Enter');
  const coco = window.getByRole('dialog', { name: 'Import COCO annotations' });
  await coco.getByLabel('COCO JSON file').setInputFiles({
    name: 'packaged-labels.json', mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify({
      images: [{ id: 1, file_name: 'packaged.png', width: 80, height: 60 }],
      categories: [{ id: 1, name: 'external object' }],
      annotations: [
        { id: 1, image_id: 1, category_id: 1, bbox: [3, 3, 5, 5] },
        { id: 2, image_id: 1, category_id: 1, iscrowd: 1 },
      ],
    })),
  });
  await coco.getByRole('button', { name: 'Preview annotation import' }).press('Enter');
  const mapping = coco.getByRole('combobox', { name: 'COCO class external object (1)' });
  await mapping.press('ArrowDown');
  await coco.getByRole('button', { name: 'Preview annotation import' }).press('Enter');
  await expect(coco.getByText('1 annotations ready to import')).toBeVisible();
  await expect(coco.getByText(/1 ready · 0 duplicates · 1 skipped/)).toBeVisible();
  await coco.getByRole('button', { name: 'Import reviewed annotations' }).press('Enter');
  await expect(coco.getByText('1 annotations imported')).toBeVisible();
  await window.keyboard.press('Escape');
  await expect(coco).toHaveCount(0);
  const imported = await savedAnnotations(window, upload.media[0].id);
  expect(imported.some((row) => row.bbox.x === 3 && row.bbox.y === 3 && row.bbox.w === 5 && row.bbox.h === 5)).toBe(true);

  await window.getByTestId('nav-item-inference').press('Enter');
  await window.getByRole('button', { name: 'Open inference jobs' }).press('Enter');
  let jobs = window.getByRole('region', { name: 'Resumable inference jobs' });
  await jobs.getByRole('checkbox', { name: 'Simulate job predictions' }).press('Space');
  await jobs.getByRole('checkbox', { name: 'packaged.png' }).press('Space');
  await jobs.getByRole('checkbox', { name: 'second.png' }).press('Space');
  await jobs.getByRole('button', { name: 'Create inference job' }).press('Enter');
  let releaseFirstStep;
  const paused = new Promise((resolve) => { releaseFirstStep = resolve; });
  await window.route('**/inference-jobs/*/step', async (route) => {
    await paused;
    await route.continue();
  }, { times: 1 });
  await jobs.getByRole('button', { name: 'Start inference job' }).press('Enter');
  await jobs.getByRole('button', { name: 'Pause after current item' }).press('Enter');
  releaseFirstStep();
  await expect(jobs.getByText('1 of 2 processed')).toBeVisible();
  await close();
  window = await launch();
  await expectOnline(window);
  await window.getByRole('button', { name: 'Open Workspace' }).press('Enter');
  await window.getByTestId('nav-item-inference').press('Enter');
  await window.getByRole('button', { name: 'Open inference jobs' }).press('Enter');
  jobs = window.getByRole('region', { name: 'Resumable inference jobs' });
  await jobs.getByRole('option', { name: '2 project images · 1/2 · demo' }).waitFor({ state: 'attached' });
  await jobs.getByRole('combobox', { name: 'Saved inference job' }).press('ArrowDown');
  await jobs.getByRole('button', { name: 'Resume inference job' }).press('Enter');
  await expect(jobs.getByText('2 of 2 processed · Finished')).toBeVisible();
  await expect(jobs.getByRole('img', { name: 'second.png' })).toBeVisible();
  await expect.poll(async () => jobs.getByRole('img', { name: 'second.png' }).evaluate((image) => image.naturalWidth)).toBe(80);

  // Give the packaged renderer distinct prediction fixtures. Real inference is covered by the CPU test.
  const variants = [
    { id: 'comparison-primary', version: 1, stage: 'Production' },
    { id: 'comparison-alternate', version: 2, stage: 'Staging' },
  ];
  const fixtures = new DatabaseSync(catalog);
  try {
    const insert = fixtures.prepare(`
      INSERT INTO model_versions (id, project_id, training_run_id, version, stage, created_at, updated_at)
      VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
    `);
    for (const variant of variants) insert.run(variant.id, result.project.id, interrupted.id, variant.version, variant.stage);
  } finally {
    fixtures.close();
  }
  await window.evaluate(([first, second]) => {
    const request = window.fetch.bind(window);
    window.comparisonRequests = [];
    window.fetch = async (input, options) => {
      const url = new URL(input, window.location.origin);
      const model = url.searchParams.get('model_version_id');
      const match = url.pathname.match(/^\/media\/([^/]+)\/infer$/);
      if (!match || ![first.id, second.id].includes(model)) return request(input, options);
      window.comparisonRequests.push([match[1], model]);
      const x = model === first.id ? 8 : 24;
      return Response.json({
        execution_mode: 'real', latency_ms: 12,
        detections: [{ confidence: 0.9, class_id: 'fixture', class_name: 'Object', bbox: { x, y: 10, w: 10, h: 12 } }],
      });
    };
  }, variants);
  await window.getByTestId('nav-item-labeling').press('Enter');
  await expect(window.getByTestId('nav-item-labeling')).toHaveAttribute('aria-current', 'page');
  await window.getByTestId('nav-item-inference').press('Enter');
  const modelSelect = window.getByRole('combobox', { name: 'Model', exact: true });
  await modelSelect.locator(`option[value="${variants[0].id}"]`).waitFor({ state: 'attached' });
  await modelSelect.press('End');
  await expect(modelSelect).toHaveValue(variants[0].id);
  await window.getByRole('combobox', { name: 'Comparison model' }).press('ArrowDown');
  const storedImage = window.getByRole('combobox', { name: 'Stored image' });
  await storedImage.press('ArrowDown');
  await window.getByRole('button', { name: 'Run on image' }).press('Enter');
  const primary = window.getByRole('figure', { name: 'Primary predictions' });
  const alternate = window.getByRole('figure', { name: /Comparison predictions/ });
  await expect(primary.getByTestId('prediction-box')).toHaveCSS('left', '8px');
  await expect(alternate.getByTestId('prediction-box')).toHaveCSS('left', '24px');
  const comparisonRequests = await window.evaluate(() => window.comparisonRequests);
  const selectedId = await storedImage.inputValue();
  expect(comparisonRequests).toEqual([[selectedId, variants[0].id], [selectedId, variants[1].id]]);
  expect((await alternate.boundingBox()).x).toBeGreaterThan((await primary.boundingBox()).x);

  const maintenance = await window.evaluate(async ({ project, media }) => {
    async function request(path, options) {
      const response = await fetch(path, options);
      if (!response.ok) throw new Error(await response.text());
      return response.json();
    }
    const updated = await request(`/projects/${project.id}`, {
      method: 'PATCH', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ classes: [
        ...project.classes.map(({ name, color }) => ({ name, color })),
        { name: 'Merged object', color: '#2563eb' },
      ] }),
    });
    const source = project.classes[0];
    const destination = updated.classes.find(label => label.name === 'Merged object');
    const affected = await Promise.all(media.map(async ({ id }) => ({
      mediaId: id,
      annotations: (await request(`/media/${id}/annotations`)).filter(row => row.project_class_id === source.id),
    })));
    return { source, destination, affected: affected.filter(image => image.annotations.length > 0) };
  }, { project: result.project, media: upload.media });
  const affectedCount = maintenance.affected.reduce((count, image) => count + image.annotations.length, 0);
  expect(affectedCount).toBeGreaterThan(0);
  await window.reload();
  await window.getByRole('button', { name: 'Open Workspace' }).press('Enter');
  await window.getByRole('button', { name: 'Settings', exact: true }).press('Enter');
  const activeLabel = window.getByRole('combobox', { name: 'Active label' });
  await expect(activeLabel).toHaveValue(maintenance.source.id);
  const replacement = window.getByRole('combobox', { name: 'Replacement label' });
  await replacement.press('End');
  await expect(replacement).toHaveValue(maintenance.destination.id);
  await window.getByRole('button', { name: 'Preview impact' }).press('Enter');
  await expect(window.getByText(
    `Move ${affectedCount} annotations across ${maintenance.affected.length} images from ${maintenance.source.name} to Merged object.`,
  )).toBeVisible();
  await window.getByRole('button', { name: 'Confirm merge' }).press('Enter');
  await expect(window.getByText('Labels merged.', { exact: true })).toBeVisible();
  await expect(activeLabel).toHaveValue(maintenance.destination.id);
  await window.reload();
  for (const image of maintenance.affected) {
    const stored = await savedAnnotations(window, image.mediaId);
    expect(stored).toEqual(expect.arrayContaining(image.annotations.map(annotation =>
      expect.objectContaining({ id: annotation.id, project_class_id: maintenance.destination.id, bbox: annotation.bbox }),
    )));
  }
  const classesAfterMerge = await window.evaluate(async (projectId) => {
    const response = await fetch(`/projects/${projectId}`);
    if (!response.ok) throw new Error(await response.text());
    return (await response.json()).classes;
  }, result.project.id);
  expect(classesAfterMerge.some(label => label.id === maintenance.source.id)).toBe(false);
  await window.getByRole('button', { name: 'Open Workspace' }).press('Enter');
  await window.getByRole('navigation', { name: 'Workspace' }).getByRole('button', { name: 'Labeling' }).press('Enter');
  for (const [kind, color] of [['folder', 70], ['archive', 90]]) {
    const fixture = await importFixture(window, kind, color);
    window = await verifyImportRecovery(window, result.project.id, kind, fixture);
  }
  expect(externalRequests).toEqual([]);
  await close();
  if (process.platform === 'linux') {
    for (const parts of [['@vision-studio', 'desktop'], ['CV Studio']]) {
      const configHome = join(temporary, parts.length === 2 ? 'original-package-profile' : 'original-branded-profile');
      const legacy = join(configHome, ...parts);
      await mkdir(legacy, { recursive: true });
      await copyFile(catalog, join(legacy, 'vision_studio.db'));
      window = await launch({ expectedProfile: legacy, configHome });
      await expectOnline(window);
      await expect(window.getByText('Packaged workspace', { exact: true })).toBeVisible();
      await close();
    }
  }
  console.log('Packaged Electron passed folder and ZIP import recovery, keyboard COCO annotation import, inference job restart, guided setup and labeling, persisted Settings, label merge, catalog upgrade, draft and review safeguards, and training event replay.');
} catch (error) {
  const diagnostic = await readFile(join(profile, 'backend.log'), 'utf8').catch(() => '');
  if (diagnostic) console.error(diagnostic);
  throw error;
} finally {
  await close();
  await rm(temporary, { recursive: true, force: true });
}
