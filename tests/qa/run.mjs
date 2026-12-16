import { spawn } from 'node:child_process';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { preview } from 'vite';

const root = fileURLToPath(new URL('../../', import.meta.url));
const workspace = await mkdtemp(join(tmpdir(), 'vision-qa-live-'));
const database = join(workspace, 'catalog.db');
const python = process.env.VISIONSTUDIO_PYTHON ?? join(root, '.venv/bin/python');
let renderer;
let api;

function run(command, args, extraEnv) {
  return new Promise((resolve, reject) => {
    const child = spawn(command, args, { cwd: root, env: { ...process.env, ...extraEnv }, stdio: 'inherit' });
    child.once('error', reject);
    child.once('exit', (code) => resolve(code ?? 1));
  });
}

try {
  if (await run('npm', ['run', 'build:frontend'])) throw new Error('Renderer build failed.');
  api = spawn(python, ['-m', 'uvicorn', 'apps.backend.src.main:app', '--host', '127.0.0.1', '--port', '0'], {
    cwd: workspace,
    env: {
      ...process.env, PYTHONPATH: root, DATABASE_URL: `sqlite+aiosqlite:///${database}`,
      NO_ALBUMENTATIONS_UPDATE: '1',
    },
    stdio: ['ignore', 'ignore', 'pipe'],
  });
  const backend = await new Promise((resolve, reject) => {
    let logs = '';
    const timer = setTimeout(() => reject(new Error(`Backend startup timed out\n${logs}`)), 30000);
    api.stderr.on('data', (chunk) => {
      logs += chunk;
      const address = logs.match(/Uvicorn running on (http:\/\/127\.0\.0\.1:\d+)/)?.[1];
      if (address) {
        clearTimeout(timer);
        resolve(address);
      }
    });
    api.once('exit', (code) => {
      clearTimeout(timer);
      reject(new Error(`Backend exited with code ${code}\n${logs}`));
    });
    api.once('error', (error) => {
      clearTimeout(timer);
      reject(error);
    });
  });
  renderer = await preview({
    configFile: false, root: join(root, 'apps/frontend'),
    preview: {
      host: '127.0.0.1', port: 0, open: false,
      proxy: { '/api': { target: backend, ws: true, rewrite: (value) => value.replace(/^\/api/, '') } },
    },
  });
  process.exitCode = await run('node', [
    join(root, 'node_modules/@playwright/test/cli.js'), 'test', '--config', 'tests/qa/playwright.config.ts',
    ...process.argv.slice(2),
  ], {
    VISION_QA_URL: `http://127.0.0.1:${renderer.httpServer.address().port}`,
    VISION_QA_DB: database,
    VISIONSTUDIO_PYTHON: python,
  });
} finally {
  if (renderer) await new Promise((resolve) => renderer.httpServer.close(resolve));
  if (api?.pid && api.exitCode === null) {
    const stopped = new Promise((resolve) => api.once('exit', resolve));
    api.kill();
    await stopped;
  }
  await rm(workspace, { recursive: true, force: true });
}
