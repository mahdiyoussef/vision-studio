import { createHash } from 'node:crypto';
import { mkdtemp, readFile, readdir, readlink, realpath, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { _electron as electron, expect } from '@playwright/test';

if (!process.argv[2]) throw new Error('Pass the packaged ML-enabled Vision Studio executable.');
const interrupt = process.argv.includes('--interrupt');
if (interrupt && process.platform !== 'linux') throw new Error('Forced backend interruption requires Linux.');
const executable = resolve(process.argv[2]);
const profile = await mkdtemp(resolve(tmpdir(), 'visionstudio-packaged-ml-'));
const runName = 'Offline CPU acceptance';
const epochs = interrupt ? 4 : 1;
let app;

async function launch() {
  const env = {
    ...process.env,
    NO_ALBUMENTATIONS_UPDATE: '1',
    VISION_STUDIO_FORCE_SIM: '',
    YOLO_AUTOINSTALL: 'false',
    YOLO_CONFIG_DIR: profile,
  };
  delete env.ELECTRON_RUN_AS_NODE;
  app = await electron.launch({
    executablePath: executable,
    cwd: dirname(executable),
    chromiumSandbox: true,
    args: [`--user-data-dir=${profile}`],
    env,
  });
  expect(await app.evaluate(({ app }) => ({
    packaged: app.isPackaged,
    userData: app.getPath('userData'),
  }))).toEqual({ packaged: true, userData: profile });
  const page = await app.firstWindow();
  await page.context().route(/^https?:\/\/(?!127\.0\.0\.1[:/])/, route => route.abort());
  await expect(page.getByTestId('status-text')).toHaveText('Backend: Connected', { timeout: 30000 });
  return page;
}

function get(page, path) {
  return page.evaluate(async (url) => {
    const response = await fetch(url);
    if (!response.ok) throw new Error(`${url}: ${await response.text()}`);
    return response.json();
  }, path);
}

function trainingEvents(page, id, after, untilMetric) {
  return page.evaluate(({ id, after, untilMetric }) => new Promise((resolve, reject) => {
    const url = new URL(`/ws/training-runs/${id}?after=${after}`, location.href);
    url.protocol = 'ws:';
    const socket = new WebSocket(url);
    const events = [];
    const finish = (error) => {
      clearTimeout(timer);
      socket.close();
      if (error) reject(error);
      else resolve(events);
    };
    const timer = setTimeout(() => finish(new Error('Training event replay timed out')), 180000);
    socket.onmessage = ({ data }) => {
      const event = JSON.parse(data);
      events.push(event);
      if ((untilMetric && event.type === 'metric') || ['completed', 'failed', 'cancelled'].includes(event.status)) {
        finish();
      }
    };
    socket.onerror = () => finish(new Error('Training event socket failed'));
    socket.onclose = () => finish(new Error('Training event socket closed before the expected event'));
  }), { id, after, untilMetric });
}

async function bundledBackendPid() {
  const main = app.process().pid;
  const taskPath = `/proc/${main}/task`;
  const children = await Promise.all((await readdir(taskPath)).map(async thread => {
    const path = `${taskPath}/${thread}/children`;
    return (await readFile(path, 'utf8').catch(() => '')).trim().split(/\s+/).filter(Boolean);
  }));
  const bundledBinary = await realpath(join(dirname(executable), 'resources', 'backend', 'visionstudio-api'));
  const pids = await Promise.all([...new Set(children.flat())].map(async pid => {
    const [binary, cwd] = await Promise.all([
      readlink(`/proc/${pid}/exe`).catch(() => null),
      readlink(`/proc/${pid}/cwd`).catch(() => null),
    ]);
    return binary === bundledBinary && cwd === profile ? Number(pid) : null;
  }));
  const backend = pids.filter(Number.isInteger);
  expect(backend).toHaveLength(1);
  return backend[0];
}

try {
  let page = await launch();
  // Seed the fixture through the bundled API. Architecture YAML avoids a pretrained weights download.
  const fixture = await page.evaluate(async ({ name, epochs }) => {
    async function post(path, payload, method = 'POST') {
      const json = !(payload instanceof FormData);
      const response = await fetch(path, {
        method,
        headers: json ? { 'Content-Type': 'application/json' } : undefined,
        body: json ? JSON.stringify(payload) : payload,
      });
      if (!response.ok) throw new Error(`${path}: ${await response.text()}`);
      return response.json();
    }

    const project = await post('/projects', {
      name, task_type: 'detection', classes: [{ name: 'Square' }],
    });
    const root = `/projects/${project.id}`;
    const files = new FormData();
    for (let index = 0; index < 9; index++) {
      const canvas = document.createElement('canvas');
      canvas.width = 80;
      canvas.height = 64;
      const context = canvas.getContext('2d');
      // The third image duplicates the second, which is grouped with the first.
      context.fillStyle = `rgb(20, ${20 + (index === 2 ? 1 : index) * 2}, 30)`;
      context.fillRect(0, 0, 80, 64);
      context.fillStyle = 'white';
      context.fillRect(5, 9, 18, 18);
      files.append('files', await new Promise(complete => canvas.toBlob(complete)), `square-${index}.png`);
    }

    const { media_assets: images } = await post(`${root}/media`, files);
    for (const index of [0, 1]) {
      const image = images.find(asset => asset.filename === `square-${index}.png`);
      await post(`/media/${image.id}/capture-group`, { capture_group: 'same-capture' }, 'PATCH');
    }
    for (const image of images) {
      const geometry = { x: 5, y: 9, w: 18, h: 18 };
      await post(`/media/${image.id}/annotations`, [{
        project_class_id: project.classes[0].id, annotation_type: 'box',
        coordinates: geometry, bbox: geometry, area: 324,
      }]);
    }
    const snapshot = await post(`${root}/dataset-versions`, { train_ratio: 0.6, holdout_ratio: 0.2 });
    const run = await post(`${root}/training-runs`, {
      name, model_variant: 'yolov8n.yaml', dataset_version_id: snapshot.id,
      config_yaml: `epochs: ${epochs}\nimgsz: 64\nbatch: 2\nworkers: 0\nseed: 123\ndevice: cpu`,
    });
    return { root, imageCount: images.length, runId: run.id, datasetId: snapshot.id };
  }, { name: runName, epochs });
  expect(fixture.imageCount).toBe(9);

  const runPath = `/training-runs/${fixture.runId}`;
  const manifestPath = `/dataset-versions/${fixture.datasetId}/manifest`;
  const frozen = await get(page, manifestPath);
  const grouped = [0, 1, 2].map(index => frozen.manifest.images.find(image => image.file_name === `square-${index}.png`));
  expect(grouped[0].sha256).not.toBe(grouped[1].sha256);
  expect(grouped[1].sha256).toBe(grouped[2].sha256);
  expect(grouped.map(image => image.capture_group ?? null)).toEqual(['same-capture', 'same-capture', null]);
  expect(new Set(grouped.map(image => image.split)).size).toBe(1);
  expect(new Set(frozen.manifest.images.map(image => image.split))).toEqual(new Set(['train', 'val', 'holdout']));
  if (interrupt) {
    const pid = await bundledBackendPid();
    const firstEvent = (await trainingEvents(page, fixture.runId, 0, true)).at(-1);
    expect(firstEvent).toMatchObject({ attempt: 1, type: 'metric', data: { epoch: 1 } });
    process.kill(pid, 'SIGKILL');
    const retry = page.getByRole('button', { name: 'Retry startup' });
    await expect(retry).toBeFocused();
    const catalog = new DatabaseSync(join(profile, 'vision_studio.db'), { readOnly: true });
    try {
      const interrupted = catalog.prepare(
        'SELECT status, attempt, checkpoint_path FROM training_runs WHERE id = ?',
      ).get(fixture.runId);
      expect(interrupted).toEqual({ status: 'running', attempt: 1, checkpoint_path: null });
    } finally {
      catalog.close();
    }

    await retry.press('Enter');
    await expect(page.getByTestId('status-text')).toHaveText('Backend: Connected', { timeout: 30000 });
    expect(await bundledBackendPid()).not.toBe(pid);
    const replay = await trainingEvents(page, fixture.runId, firstEvent.cursor, false);
    const cursors = replay.map(event => event.cursor);
    expect(cursors).toEqual([...new Set(cursors)].sort((left, right) => left - right));
    expect(cursors.every(cursor => cursor > firstEvent.cursor)).toBe(true);
    expect(replay).toContainEqual(expect.objectContaining({ status: 'running', attempt: 2, reset_metrics: true }));
    expect(replay.filter(event => event.type === 'metric' && event.attempt === 2).map(event => event.data.epoch))
      .toEqual(Array.from({ length: epochs }, (_, index) => index + 1));
    expect(await get(page, manifestPath)).toEqual(frozen);
  }

  await expect.poll(async () => (await get(page, runPath)).status, { timeout: 180000 })
    .toMatch(/^(completed|failed|cancelled)$/);
  const run = await get(page, runPath);
  expect(run.status, run.error_message ?? 'CPU training').toBe('completed');
  expect(run).toMatchObject({ execution_mode: 'real', device: 'cpu', dataset_version_id: fixture.datasetId });
  expect(run.attempt).toBe(interrupt ? 2 : 1);
  expect(run.metrics_history).toHaveLength(epochs);
  expect((await readFile(run.checkpoint_path)).byteLength).toBeGreaterThan(0);

  await app.close();
  app = undefined;
  page = await launch();
  expect(await get(page, runPath)).toMatchObject({ id: fixture.runId, status: 'completed' });

  await page.getByRole('button', { name: 'Open Workspace' }).press('Enter');
  await page.getByRole('navigation', { name: 'Workspace' }).getByRole('button', { name: 'Runs & models' }).press('Enter');
  await page.getByRole('button', { name: 'Register', exact: true }).press('Enter');
  await page.getByRole('button', { name: 'Stage', exact: true }).press('Enter');
  await expect(page.getByText('Staging', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Promote', exact: true })).toBeDisabled();

  const benchmarkRun = page.getByRole('combobox', { name: 'Training run to benchmark' });
  await benchmarkRun.press('Home');
  await benchmarkRun.press('ArrowDown');
  await expect(benchmarkRun).toHaveValue(fixture.runId);
  await page.getByRole('button', { name: 'Evaluate reserved holdout' }).press('Enter');
  const benchmarks = page.getByRole('table', { name: 'Measured CPU benchmarks' });
  await expect(benchmarks.getByRole('row', { name: /Offline CPU acceptance.*Holdout/ }))
    .toContainText('CPU', { timeout: 180000 });

  await page.getByRole('spinbutton', { name: 'Minimum mAP50', exact: true }).fill('0');
  await page.getByRole('button', { name: 'Save release policy' }).press('Enter');
  await expect(page.getByText('Release quality policy saved.')).toBeVisible();
  await page.getByRole('button', { name: 'Promote', exact: true }).press('Enter');
  await expect(page.getByText('Production', { exact: true })).toBeVisible();

  const [model] = await get(page, `${fixture.root}/models`);
  const card = await get(page, `/models/${model.id}/card`);
  expect(card.model).toMatchObject({ stage: 'Production', training_run_id: fixture.runId });
  expect(card.evaluation).toMatchObject({
    evaluation_split: 'holdout', measurement_status: 'measured', dataset_version_id: fixture.datasetId,
  });
  expect(card.checkpoint_sha256).toBe(createHash('sha256').update(await readFile(run.checkpoint_path)).digest('hex'));
  expect(card.artifact_sha256).toMatch(/^[a-f0-9]{64}$/);
  expect(card.history).toEqual(expect.arrayContaining([expect.objectContaining({
    to_stage: 'Production',
    release_evidence: expect.objectContaining({
      artifact_sha256: card.artifact_sha256,
      passed: true,
      checks: expect.objectContaining({ min_map50: expect.objectContaining({ limit: 0, passed: true }) }),
    }),
  })]));

  const changedImage = grouped[0];
  const annotationId = await page.evaluate(async (id) => {
    const path = `/media/${id}/annotations`;
    const current = await fetch(path);
    if (!current.ok) throw new Error(await current.text());
    const [annotation] = await current.json();
    const geometry = { ...annotation.bbox, x: 8 };
    const saved = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'If-Match': current.headers.get('ETag') },
      body: JSON.stringify([{
        id: annotation.id, project_class_id: annotation.project_class_id, annotation_type: 'box',
        coordinates: geometry, bbox: geometry, area: annotation.area,
      }]),
    });
    if (!saved.ok) throw new Error(await saved.text());
    const [row] = await saved.json();
    return row.id;
  }, changedImage.media_id);

  const nav = page.getByRole('navigation', { name: 'Workspace' });
  await page.getByRole('textbox', { name: 'Snapshot description' }).fill('Edited square');
  await page.getByRole('button', { name: 'Snapshot', exact: true }).press('Enter');
  const diffButton = page.getByRole('button', { name: 'Diff v1 vs v2' });
  await expect(diffButton).toBeVisible();
  const [latest] = await get(page, `${fixture.root}/dataset-versions`);
  const diffPath = `/dataset-versions/${fixture.datasetId}/diff/${latest.id}`;
  const delta = await get(page, diffPath);
  expect(delta.changed_images.find(image => image.media_id === changedImage.media_id))
    .toMatchObject({ filename: 'square-0.png', annotations: [{ id: annotationId, change: 'edited' }] });
  const diff = page.getByRole('dialog', { name: /Dataset Semantic Diff/ });
  const library = page.getByRole('complementary', { name: 'Image library' });
  const imageRow = library.getByRole('button', { name: /square-0\.png/ });
  await diffButton.press('Enter');
  await expect(diff).toContainText('square-0.png');
  await diff.getByRole('button', { name: 'square-0.png', exact: true }).press('Enter');
  await expect(imageRow).toHaveAttribute('aria-current', 'true');
  await nav.getByRole('button', { name: 'Runs & models', exact: true }).press('Enter');
  await diffButton.press('Enter');
  await diff.getByRole('button', { name: `Square · edited · ${annotationId.slice(0, 8)}` }).press('Enter');
  await expect(imageRow).toHaveAttribute('aria-current', 'true');
  await expect(page.getByRole('combobox', { name: 'Annotation', exact: true })).toHaveValue(annotationId);
  await expect(page.getByRole('spinbutton', { name: 'X coordinate' })).toHaveValue('8');
  expect(await get(page, manifestPath)).toEqual(frozen);

  console.log(`Packaged CPU training, ${interrupt ? 'forced backend recovery with ordered replay' : 'restart'}, holdout evaluation, audited promotion, grouped splits and dataset diff links passed.`);
} catch (error) {
  const diagnostic = await readFile(join(profile, 'backend.log'), 'utf8').catch(() => '');
  if (diagnostic) console.error(diagnostic);
  throw error;
} finally {
  try {
    if (app) await app.close();
  } finally {
    await rm(profile, { recursive: true, force: true });
  }
}
