import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { join } from 'node:path';
import { python, root } from './python.mjs';

const renderer = join(root, 'apps/frontend/dist/index.html');
if (!existsSync(renderer)) {
  throw new Error('Build the production renderer with npm run build:frontend before packaging.');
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
const excluded = ['torch', 'torchvision', 'ultralytics', 'onnx', 'onnxruntime', 'pytest', 'matplotlib', 'IPython', 'pandas', 'tkinter'];
const result = spawnSync(python, [
  '-s', '-m', 'PyInstaller', '--copy-metadata', 'albumentations', '--collect-all', 'rasterio',
  '--noconfirm', '--onedir', '--name', 'visionstudio-api',
  '--paths', root, '--distpath', join(build, 'backend'),
  '--specpath', build, '--workpath', join(build, 'pyinstaller'),
  ...hidden.flatMap((module) => ['--hidden-import', module]),
  ...excluded.flatMap((module) => ['--exclude-module', module]),
  join(root, 'services/api/desktop_entry.py'),
], {
  cwd: root, stdio: 'inherit',
  env: { ...process.env, NO_ALBUMENTATIONS_UPDATE: '1' },
});
if (result.error) throw result.error;
if (result.status !== 0) {
  console.error('Install the packaged backend build requirements with pip install -r services/api/requirements-desktop.txt.');
}
process.exitCode = result.status ?? 1;
