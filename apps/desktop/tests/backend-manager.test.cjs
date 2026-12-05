const assert = require('node:assert/strict');
const { test } = require('node:test');
const { mkdtemp, rm } = require('node:fs/promises');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const { BackendManager, SESSION_HEADER } = require('../dist/backend-manager');

async function fixture(t, mode, options = {}) {
  const dataDir = await mkdtemp(join(tmpdir(), 'visionstudio-manager-'));
  const manager = new BackendManager({
    executable: process.execPath,
    args: [join(__dirname, 'backend-fixture.cjs'), mode],
    dataDir, startupTimeoutMs: 2500, onExit: () => {}, ...options,
  });
  t.after(async () => {
    await manager.stop();
    await rm(dataDir, { recursive: true, force: true });
  });
  return manager;
}

test('deduplicates startup and shuts down the managed child on stdin close', async (t) => {
  const manager = await fixture(t, 'ok', { onExit: () => assert.fail('unexpected exit') });
  const start = manager.start();
  assert.equal(manager.start(), start);
  const connection = await start;
  const response = await fetch(`${connection.origin}/health`, { headers: { [SESSION_HEADER]: connection.token } });
  assert.equal(response.status, 200);
  await manager.stop();
  await assert.rejects(fetch(connection.origin, { signal: AbortSignal.timeout(1500) }));
});

test('reports an unexpected exit and starts a fresh session on retry', async (t) => {
  let onExit;
  const exited = new Promise((resolve) => { onExit = resolve; });
  const manager = await fixture(t, 'ok', { onExit });
  const first = await manager.start();
  await fetch(`${first.origin}/exit`, { headers: { [SESSION_HEADER]: first.token } });
  assert.match(await exited, /exit 42/);
  const second = await manager.start();
  assert.notEqual(first.token, second.token);
  assert.equal((await fetch(`${second.origin}/health`, { headers: { [SESSION_HEADER]: second.token } })).status, 200);
});

test('rejects a missing binary and can retry after a spawn error', async (t) => {
  const manager = await fixture(t, 'ok', { executable: join(tmpdir(), 'no-visionstudio-binary') });
  for (let attempt = 0; attempt < 2; attempt++) {
    await assert.rejects(manager.start(), /Could not start the bundled backend/);
  }
});

test('rejects invalid ports, unexpected health and missing readiness', async (t) => {
  await assert.rejects((await fixture(t, 'bad-port')).start(), /invalid local port/);
  await assert.rejects((await fixture(t, 'reject-health')).start(), /health check/);
  await assert.rejects((await fixture(t, 'no-ready', { startupTimeoutMs: 150 })).start(), /in time/);
});
