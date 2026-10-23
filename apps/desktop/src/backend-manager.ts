import { spawn, ChildProcess } from 'child_process';
import path from 'path';
import http from 'http';

export class BackendManager {
  private process: ChildProcess | null = null;
  private port: number;
  private host: string;

  constructor(port = 8000, host = '127.0.0.1') {
    this.port = port;
    this.host = host;
  }

  public async start(): Promise<void> {
    const isDev = process.env.NODE_ENV !== 'production';
    const rootDir = path.resolve(__dirname, '../../..');

    const pythonExecutable = isDev
      ? path.join(rootDir, '.venv/bin/python3')
      : 'python3';

    console.log(`[BackendManager] Starting FastAPI backend on http://${this.host}:${this.port}...`);

    this.process = spawn(
      pythonExecutable,
      ['-m', 'uvicorn', 'services.api.main:app', '--host', this.host, '--port', this.port.toString()],
      {
        cwd: rootDir,
        env: {
          ...process.env,
          PYTHONPATH: rootDir,
        },
      }
    );

    this.process.stdout?.on('data', (data) => {
      console.log(`[FastAPI stdout]: ${data.toString().trim()}`);
    });

    this.process.stderr?.on('data', (data) => {
      console.error(`[FastAPI stderr]: ${data.toString().trim()}`);
    });

    this.process.on('close', (code) => {
      console.log(`[BackendManager] FastAPI process exited with code ${code}`);
      this.process = null;
    });

    // Wait for health check confirmation
    await this.waitForHealth(15000);
  }

  public stop(): void {
    if (this.process) {
      console.log('[BackendManager] Stopping FastAPI backend process...');
      this.process.kill('SIGTERM');
      this.process = null;
    }
  }

  private async waitForHealth(timeoutMs: number): Promise<void> {
    const startTime = Date.now();
    while (Date.now() - startTime < timeoutMs) {
      try {
        const isHealthy = await this.checkHealth();
        if (isHealthy) {
          console.log('[BackendManager] FastAPI backend is healthy!');
          return;
        }
      } catch {
        // Retry
      }
      await new Promise((resolve) => setTimeout(resolve, 500));
    }
    console.warn('[BackendManager] FastAPI health check timed out. Proceeding anyway...');
  }

  public checkHealth(): Promise<boolean> {
    return new Promise((resolve) => {
      const req = http.get(`http://${this.host}:${this.port}/health`, (res) => {
        resolve(res.statusCode === 200);
      });
      req.on('error', () => resolve(false));
      req.end();
    });
  }
}
