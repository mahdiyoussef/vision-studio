import { execFileSync, spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdtemp, readFile, rm, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { delimiter, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect } from '@playwright/test';

const root = fileURLToPath(new URL('../../', import.meta.url));
const workspace = await mkdtemp(join(tmpdir(), 'visionstudio-training-recovery-'));
const python = process.env.VISIONSTUDIO_PYTHON ?? join(root, '.venv/bin/python');
const real = process.env.VISIONSTUDIO_TEST_REAL_CPU === '1';
const epochs = real ? 3 : 30;
let backend;
let log = '';
let trainingLog = '';

async function startBackend() {
  log = '';
  trainingLog = '';
  backend = spawn(python, [
    '-m', 'uvicorn', 'apps.backend.src.main:app', '--host', '127.0.0.1', '--port', '0',
  ], {
    cwd: workspace,
    env: {
      ...process.env,
      PYTHONPATH: [root, process.env.PYTHONPATH].filter(Boolean).join(delimiter),
      DATABASE_URL: 'sqlite+aiosqlite:///./catalog.db',
      NO_ALBUMENTATIONS_UPDATE: '1',
      VISION_STUDIO_FORCE_SIM: '',
    },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  backend.stdout.on('data', (chunk) => { trainingLog = (trainingLog + chunk).slice(-5000); });
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`API startup timed out.\n${log}`)), 30000);
    backend.stderr.on('data', (chunk) => {
      log += chunk;
      const origin = log.match(/Uvicorn running on (http:\/\/127\.0\.0\.1:\d+)/)?.[1];
      if (origin) {
        clearTimeout(timer);
        resolve(origin);
      }
    });
    backend.once('exit', (code) => { clearTimeout(timer); reject(new Error(`API stopped (${code}).\n${log}`)); });
    backend.once('error', (error) => { clearTimeout(timer); reject(error); });
  });
}

async function stopBackend(signal) {
  const child = backend;
  backend = undefined;
  if (!child?.pid || child.exitCode !== null || child.signalCode !== null) return;
  const exited = once(child, 'exit');
  child.kill(signal);
  const timer = setTimeout(() => child.kill('SIGKILL'), 4000);
  try { await exited; } finally { clearTimeout(timer); }
}

async function request(origin, path, body) {
  const response = await fetch(`${origin}${path}`, body === undefined ? undefined : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
  expect(response.ok, await response.clone().text()).toBe(true);
  return response.json();
}

function readEvents(origin, runId, after, isLast) {
  const url = new URL(`/ws/training-runs/${runId}`, origin);
  if (after !== undefined) url.searchParams.set('after', String(after));
  url.protocol = 'ws:';
  const socket = new WebSocket(url);
  return new Promise((resolve, reject) => {
    const events = [];
    const finish = (error) => {
      clearTimeout(timer);
      socket.close();
      if (error) reject(error);
      else resolve(events);
    };
    const timer = setTimeout(() => {
      const progress = events.map((event) => ({ type: event.type, status: event.status, attempt: event.attempt, epoch: event.data?.epoch }));
      finish(new Error(`Timed out waiting for training events.\n${JSON.stringify(progress)}\n${log}\n${trainingLog}`));
    }, real ? 190000 : 20000);
    socket.onmessage = ({ data }) => {
      const event = JSON.parse(data);
      events.push(event);
      if (isLast(event)) finish();
    };
    socket.onerror = () => finish(new Error('Could not connect to the training event stream.'));
    socket.onclose = () => finish(new Error('Training event stream closed before the expected event.'));
  });
}

async function addRealFixture(origin, project) {
  // A small detection architecture keeps CPU recovery acceptance practical on shared runners.
  await writeFile(join(workspace, 'recovery-detector.yaml'), `nc: 1
backbone:
  - [-1, 1, Conv, [8, 3, 2]]
  - [-1, 1, Conv, [8, 3, 2]]
  - [-1, 1, Conv, [8, 3, 2]]
head:
  - [[2], 1, Detect, [nc]]
`);
  execFileSync(python, ['-c', `
from PIL import Image, ImageDraw
for index in range(6):
    image = Image.new("RGB", (80, 64), (20, 20 + index * 2, 30))
    left, top = 5 + index * 3, 9 + index
    ImageDraw.Draw(image).rectangle((left, top, left + 17, top + 17), fill=(230, 240, 250))
    image.save(f"square-{index}.png")
`], { cwd: workspace });
  const files = new FormData();
  for (let index = 0; index < 6; index++) {
    const name = `square-${index}.png`;
    files.append('files', new Blob([await readFile(join(workspace, name))], { type: 'image/png' }), name);
  }
  const upload = await fetch(`${origin}/projects/${project.id}/media`, { method: 'POST', body: files });
  expect(upload.ok, await upload.clone().text()).toBe(true);
  const { media_assets: media } = await upload.json();
  expect(media).toHaveLength(6);
  for (const asset of media) {
    const index = Number(asset.filename.match(/square-(\d+)\.png/)[1]);
    const bbox = { x: 5 + index * 3, y: 9 + index, w: 18, h: 18 };
    await request(origin, `/media/${asset.id}/annotations`, [{
      project_class_id: project.classes[0].id, annotation_type: 'box', coordinates: bbox, bbox, area: 324,
    }]);
  }
}

try {
  const first = await startBackend();
  const project = await request(first, '/projects', { name: 'Recovery QA', task_type: 'detection', classes: [{ name: 'Object' }] });
  if (real) await addRealFixture(first, project);
  const runsPath = `/projects/${project.id}/training-runs`;
  const active = await request(first, runsPath, {
    name: real ? 'Interrupted CPU training' : 'Interrupted demo',
    config_yaml: real ? `epochs: ${epochs}\nimgsz: 64\nbatch: 4\nworkers: 0\nseed: 123\ndevice: cpu` : `epochs: ${epochs}`,
    model_variant: real ? 'recovery-detector.yaml' : 'yolov8n.pt',
    demo_mode: !real,
  });
  const queued = await request(first, runsPath, { name: 'Cancelled before restart', config_yaml: 'epochs: 2', demo_mode: true });
  expect(queued.status).toBe('queued');
  const cancelled = await request(first, `/training-runs/${queued.id}/cancel`, {});
  expect(cancelled.status).toBe('cancelled');
  const initial = await readEvents(first, active.id, undefined, (event) =>
    (event.type === 'metric' && event.cursor > 0) || event.status === 'failed',
  );
  const cursor = initial.at(-1).cursor;
  expect(initial.at(-1), trainingLog).toMatchObject({ type: 'metric', attempt: 1 });
  await stopBackend('SIGKILL');

  const restarted = await startBackend();
  const runPath = `/training-runs/${active.id}`;
  expect(await request(restarted, runPath)).toMatchObject({
    id: active.id, execution_mode: real ? 'real' : 'demo', dataset_version_id: active.dataset_version_id,
  });
  const replay = await readEvents(restarted, active.id, cursor, (event) => ['completed', 'failed'].includes(event.status));
  expect(replay.every((event) => event.cursor > cursor)).toBe(true);
  expect(new Set(replay.map((event) => event.cursor)).size).toBe(replay.length);
  expect(replay).toEqual(expect.arrayContaining([
    expect.objectContaining({ status: 'running', attempt: 2, reset_metrics: true }),
  ]));
  expect(replay.filter((event) => event.type === 'metric' && event.attempt === 2).map((event) => event.data.epoch))
    .toEqual(Array.from({ length: epochs }, (_, index) => index + 1));
  const completed = await request(restarted, runPath);
  expect(completed).toMatchObject({ id: active.id, status: 'completed', attempt: 2 });
  if (real) {
    expect(completed.device).toBe('cpu');
    expect(completed.dataset_version_id).toBeTruthy();
    expect((await stat(completed.checkpoint_path)).size).toBeGreaterThan(0);
  } else {
    expect(completed.checkpoint_path).toBeNull();
  }
  expect(completed.metrics_history).toHaveLength(epochs);
  expect(await request(restarted, `/training-runs/${queued.id}`)).toMatchObject({ status: 'cancelled', attempt: 0 });
  console.log(`A forced API restart recovered the same ${real ? 'real CPU' : 'demo'} job, replayed each missed event once, and preserved a queued cancellation.`);
} finally {
  await stopBackend('SIGTERM');
  await rm(workspace, { recursive: true, force: true });
}
