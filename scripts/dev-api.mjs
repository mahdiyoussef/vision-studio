import { spawn } from 'node:child_process';
import { python, root } from './python.mjs';

const child = spawn(python, ['-m', 'uvicorn', 'apps.backend.src.main:app', '--reload', '--port', '8000'], {
  cwd: root, stdio: 'inherit',
});
child.on('error', (error) => { console.error(error.message); process.exitCode = 1; });
child.on('close', (code) => { process.exitCode = code ?? 1; });
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => child.kill(signal));
