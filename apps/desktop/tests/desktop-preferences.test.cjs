const { test } = require('node:test');
const assert = require('node:assert/strict');
const { mkdir, mkdtemp, rm, writeFile } = require('node:fs/promises');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const { DesktopPreferences } = require('../dist/desktop-preferences.js');

test('persists device and export folder across restart and recovers when the folder disappears', async () => {
  const directory = await mkdtemp(join(tmpdir(), 'visionstudio-prefs-'));
  try {
    const first = new DesktopPreferences(directory);
    assert.equal(await first.readDevice(), 'auto');
    const folder = join(directory, 'exports');
    await mkdir(folder);
    await first.writeDevice('cuda:1');
    await first.writeExportDirectory(folder);
    await first.flush();
    const restarted = new DesktopPreferences(directory);
    assert.equal(await restarted.readDevice(), 'cuda:1');
    assert.equal(await restarted.readExportDirectory(), folder);
    await rm(folder, { recursive: true });
    assert.equal(await restarted.readExportDirectory(), null);
    assert.throws(() => restarted.writeDevice('cuda:1; shutdown'), /valid training device/);
    await assert.rejects(restarted.writeExportDirectory('relative'), /folder/);
    await writeFile(join(directory, 'training-device.json'), '{"device":"bad"}');
    await assert.rejects(restarted.readDevice(), /invalid/);
    await restarted.writeDevice('cpu');
    assert.equal(await restarted.readDevice(), 'cpu');
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});
