const assert = require('node:assert/strict');
const { test } = require('node:test');

async function loadProfile() {
  return import('../scripts/build-profile.mjs');
}

test('default desktop package remains demo-only', async () => {
  const { desktopBuildProfile } = await loadProfile();
  const profile = desktopBuildProfile({});

  assert.equal(profile.mlEnabled, false);
  assert.equal(profile.requirementsFile, 'requirements-desktop.txt');
  assert.equal(profile.artifactName, 'visionstudio-${version}-${os}-${arch}.${ext}');
  assert.deepEqual(profile.collectedPackages, []);
  for (const module of ['torch', 'torchvision', 'ultralytics', 'onnx', 'onnxruntime', 'matplotlib', 'pandas']) {
    assert.ok(profile.excludedModules.includes(module));
  }
});

test('ML desktop package opts into CPU runtimes and is clearly named', async () => {
  const { desktopBuildProfile } = await loadProfile();
  const profile = desktopBuildProfile({}, ['--ml']);

  assert.equal(profile.mlEnabled, true);
  assert.equal(profile.requirementsFile, 'requirements-desktop-ml.txt');
  assert.equal(profile.artifactName, 'visionstudio-${version}-${os}-${arch}-ml.${ext}');
  assert.deepEqual(profile.collectedPackages, ['torch', 'torchvision', 'ultralytics', 'onnx', 'onnxruntime']);
  for (const module of [...profile.collectedPackages, 'matplotlib', 'pandas']) {
    assert.ok(!profile.excludedModules.includes(module));
  }
});

test('desktop package profile rejects ambiguous ML flag values', async () => {
  const { desktopBuildProfile } = await loadProfile();
  assert.throws(
    () => desktopBuildProfile({ VISIONSTUDIO_DESKTOP_ML: 'true' }),
    /must be 0 or 1/,
  );
  assert.throws(
    () => desktopBuildProfile({ VISIONSTUDIO_DESKTOP_ML: '0' }, ['--ml']),
    /Do not combine --ml/,
  );
});
