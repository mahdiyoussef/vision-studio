const assert = require('node:assert/strict');
const { mkdtemp, mkdir, rm, writeFile } = require('node:fs/promises');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const { test } = require('node:test');
const { LocalJsonStore } = require('../dist/local-json-store');

const imageKey = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i;
const image = '25740dea-e9a8-472c-b7dc-7c589b61b927';
const other = '004f0c57-2d8a-4c93-8ad9-d9ce2a3f52e3';

test('draft writes are serialized and survive a new store instance', async () => {
  const directory = await mkdtemp(join(tmpdir(), 'visionstudio-drafts-'));
  try {
    const store = new LocalJsonStore(directory, imageKey);
    assert.equal(await store.read(image), null);
    await Promise.all([store.write(image, '{"first":true}'), store.write(image, '{"last":true}'), store.write(other, '{}')]);
    const reopened = new LocalJsonStore(directory, imageKey);
    assert.equal(await reopened.read(image), '{"last":true}');
    await reopened.write(image, null);
    assert.equal(await reopened.read(image), null);
    assert.equal(await reopened.read(other), '{}');
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});

test('invalid paths, oversized drafts, and failed writes preserve previous backups', async () => {
  const directory = await mkdtemp(join(tmpdir(), 'visionstudio-drafts-'));
  try {
    const store = new LocalJsonStore(directory, imageKey);
    assert.throws(() => store.read('../outside'), /Invalid local storage key/);
    assert.throws(() => store.write(image, 'x'.repeat(8 * 1024 * 1024 + 1)), /storage limit/);
    await store.write(image, '{}');
    const blocked = join(directory, `${image}.json.tmp`);
    await mkdir(blocked);
    await assert.rejects(store.write(image, '{"updated":true}'));
    assert.equal(await store.read(image), '{}');
    await rm(blocked, { recursive: true });
    await writeFile(blocked, 'partial write');
    const pending = store.write(image, '{"updated":true}');
    await store.flush();
    await pending;
    assert.equal(await store.read(image), '{"updated":true}');
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});
