import { createHash } from 'node:crypto';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, resolve } from 'node:path';
import { _electron as electron, expect } from '@playwright/test';

if (!process.argv[2]) throw new Error('Pass the packaged ML-enabled Vision Studio executable.');
const executable = resolve(process.argv[2]);
const profile = await mkdtemp(resolve(tmpdir(), 'visionstudio-packaged-ml-'));
const runName = 'Offline CPU acceptance';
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

try {
  let page = await launch();
  // Seed the fixture through the bundled API. Architecture YAML avoids a pretrained weights download.
  const fixture = await page.evaluate(async (name) => {
    async function post(path, payload) {
      const json = !(payload instanceof FormData);
      const response = await fetch(path, {
        method: 'POST',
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
      context.fillStyle = `rgb(20, ${20 + index * 2}, 30)`;
      context.fillRect(0, 0, 80, 64);
      context.fillStyle = 'white';
      context.fillRect(5, 9, 18, 18);
      files.append('files', await new Promise(complete => canvas.toBlob(complete)), `square-${index}.png`);
    }

    const { media_assets: images } = await post(`${root}/media`, files);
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
      config_yaml: 'epochs: 1\nimgsz: 64\nbatch: 2\nworkers: 0\nseed: 123\ndevice: cpu',
    });
    return { root, imageCount: images.length, runId: run.id, datasetId: snapshot.id };
  }, runName);
  expect(fixture.imageCount).toBe(9);

  const runPath = `/training-runs/${fixture.runId}`;
  await expect.poll(async () => (await get(page, runPath)).status, { timeout: 180000 })
    .toMatch(/^(completed|failed|cancelled)$/);
  const run = await get(page, runPath);
  expect(run.status, run.error_message ?? 'CPU training').toBe('completed');
  expect(run).toMatchObject({ execution_mode: 'real', device: 'cpu', dataset_version_id: fixture.datasetId });
  expect(run.metrics_history).toHaveLength(1);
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
  console.log('Packaged CPU training, restart, holdout evaluation and audited promotion passed.');
} finally {
  try {
    if (app) await app.close();
  } finally {
    await rm(profile, { recursive: true, force: true });
  }
}
