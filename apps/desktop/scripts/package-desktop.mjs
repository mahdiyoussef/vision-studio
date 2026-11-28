import { spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { root } from './python.mjs';

const require = createRequire(import.meta.url);
const electron = require('electron/package.json');
const binary = require('electron');
const result = spawnSync(process.execPath, [
  require.resolve('electron-builder/cli.js'),
  `--config.electronVersion=${electron.version}`,
  `--config.electronDist=${dirname(binary)}`,
  ...process.argv.slice(2),
], { cwd: join(root, 'apps/desktop'), stdio: 'inherit' });
if (result.error) throw result.error;
process.exitCode = result.status ?? 1;
