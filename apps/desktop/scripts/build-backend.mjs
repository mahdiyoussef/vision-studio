import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { join } from 'node:path';
import { desktopBuildProfile } from './build-profile.mjs';
import { python, root } from './python.mjs';

const renderer = join(root, 'apps/frontend/dist/index.html');
if (!existsSync(renderer)) {
  throw new Error('Build the production renderer with npm run build:frontend before packaging.');
}

const profile = desktopBuildProfile(process.env, process.argv.slice(2));
if (profile.mlEnabled) {
  const preflight = spawnSync(python, [
    '-c',
    'import onnx, onnxruntime, torch, torchvision, ultralytics; assert "CPUExecutionProvider" in onnxruntime.get_available_providers()',
  ], { cwd: root, stdio: 'inherit' });
  if (preflight.error?.code === 'ENOENT') {
    throw new Error(`Python was not found at ${python}. Set VISIONSTUDIO_PYTHON to the target build environment.`);
  }
  if (preflight.error) throw preflight.error;
  if (preflight.status !== 0) {
    throw new Error(`The ML-enabled build requires a working CPU ML runtime. Install services/api/${profile.requirementsFile} in the selected Python environment.`);
  }
}

const build = join(root, 'apps/desktop/build');
const hidden = [
  'aiosqlite',
  'sqlalchemy.dialects.sqlite.aiosqlite',
  'uvicorn.loops.asyncio',
  'uvicorn.protocols.http.h11_impl',
  'uvicorn.protocols.websockets.websockets_impl',
  'uvicorn.lifespan.on',
];
const result = spawnSync(python, [
  '-s', '-m', 'PyInstaller', '--copy-metadata', 'albumentations', '--collect-all', 'rasterio',
  '--noconfirm', '--onedir', '--name', 'visionstudio-api',
  '--paths', root, '--distpath', join(build, 'backend'),
  '--specpath', build, '--workpath', join(build, 'pyinstaller'),
  ...hidden.flatMap((module) => ['--hidden-import', module]),
  ...profile.collectedPackages.flatMap((module) => ['--collect-all', module]),
  ...profile.excludedModules.flatMap((module) => ['--exclude-module', module]),
  join(root, 'services/api/desktop_entry.py'),
], {
  cwd: root, stdio: 'inherit',
  env: { ...process.env, NO_ALBUMENTATIONS_UPDATE: '1' },
});
if (result.error?.code === 'ENOENT') {
  throw new Error(`Python was not found at ${python}. Set VISIONSTUDIO_PYTHON to the target build environment.`);
}
if (result.error) throw result.error;
if (result.status !== 0) {
  console.error(`Install the packaged backend build requirements with pip install -r services/api/${profile.requirementsFile}.`);
}
process.exitCode = result.status ?? 1;
