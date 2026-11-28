import { spawn, type ChildProcessByStdio } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { mkdir, appendFile } from 'node:fs/promises';
import { join } from 'node:path';
import { createInterface } from 'node:readline';
import type { Readable, Writable } from 'node:stream';

export interface BackendConnection {
  origin: string;
  token: string;
}

interface BackendOptions {
  executable: string;
  args: string[];
  dataDir: string;
  startupTimeoutMs?: number;
  onExit: (message: string) => void;
}

type BackendProcess = ChildProcessByStdio<Writable, Readable, Readable>;
const STARTUP_PREFIX = 'VISIONSTUDIO_READY ';
export const SESSION_HEADER = 'X-VisionStudio-Session';

export class BackendManager {
  private child?: BackendProcess;
  private startup?: Promise<BackendConnection>;
  private stopping = false;

  constructor(private readonly options: BackendOptions) {}

  start(): Promise<BackendConnection> {
    if (!this.startup) {
      this.stopping = false;
      this.startup = this.launch().catch(async (error: unknown) => {
        await this.stop();
        throw error;
      });
    }
    return this.startup;
  }

  private async launch(): Promise<BackendConnection> {
    const { executable, args, dataDir, startupTimeoutMs = 15000 } = this.options;
    await mkdir(dataDir, { recursive: true });
    if (this.stopping) throw new Error('Backend startup was cancelled.');

    const token = randomBytes(32).toString('hex');
    const env = { ...process.env, VISIONSTUDIO_DESKTOP_SESSION: token };
    delete (env as NodeJS.ProcessEnv).PYTHONPATH;
    delete (env as NodeJS.ProcessEnv).PYTHONHOME;
    const child = spawn(executable, args, {
      cwd: dataDir, env, windowsHide: true, stdio: ['pipe', 'pipe', 'pipe'],
    });
    this.child = child;
    // An already-closed pipe can report EPIPE while the parent is shutting down.
    child.stdin.on('error', () => {});
    child.stderr.on('data', (chunk: Buffer) => {
      void appendFile(join(dataDir, 'backend.log'), chunk).catch(() => {});
    });

    return new Promise((resolve, reject) => {
      let ready = false;
      let checking = false;
      let settled = false;
      const lines = createInterface({ input: child.stdout });
      const fail = (message: string) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        reject(new Error(message));
      };
      const timer = setTimeout(() => fail('The backend did not become ready in time.'), startupTimeoutMs);
      child.once('error', (error: NodeJS.ErrnoException) => fail(`Could not start the bundled backend (${error.code ?? error.name}).`));
      child.once('close', (code, signal) => {
        lines.close();
        if (this.child === child) this.child = undefined;
        const message = `The backend stopped (${signal ?? `exit ${code ?? 'unknown'}`}).`;
        if (!ready) fail(message);
        else {
          this.startup = undefined;
          if (!this.stopping) this.options.onExit(message);
        }
      });
      lines.on('line', async (line) => {
        if (line.startsWith('VISIONSTUDIO_STARTUP_ERROR ')) {
          fail(line.slice('VISIONSTUDIO_STARTUP_ERROR '.length, 500));
          return;
        }
        if (settled || checking || !line.startsWith(STARTUP_PREFIX)) return;
        const payload = line.slice(STARTUP_PREFIX.length);
        const port = Number(payload);
        if (!/^\d{1,5}$/.test(payload) || port < 1 || port > 65535) {
          fail('The backend reported an invalid local port.');
          return;
        }
        checking = true;
        const origin = `http://127.0.0.1:${port}`;
        try {
          const health = await fetch(`${origin}/health`, {
            headers: { [SESSION_HEADER]: token }, redirect: 'error',
            signal: AbortSignal.timeout(Math.min(startupTimeoutMs, 3000)),
          });
          if (!health.ok || (await health.json()).status !== 'ok') throw new Error('Invalid health response');
          if (settled || this.stopping) return;
          ready = settled = true;
          clearTimeout(timer);
          resolve({ origin, token });
        } catch {
          fail('The bundled backend did not pass its health check.');
        }
      });
    });
  }

  async stop(): Promise<void> {
    this.stopping = true;
    const child = this.child;
    if (child) {
      await new Promise<void>((resolve) => {
        const timer = setTimeout(() => child.kill('SIGKILL'), 5000);
        child.once('close', () => { clearTimeout(timer); resolve(); });
        child.stdin.end();
      });
    }
    this.startup = undefined;
  }
}
