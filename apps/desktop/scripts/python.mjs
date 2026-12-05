import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

export const root = fileURLToPath(new URL('../../../', import.meta.url));
export const python = process.env.VISIONSTUDIO_PYTHON || join(
  root, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python',
);
