import { chromium } from '@playwright/test';
import { spawn, execSync } from 'child_process';
import http from 'http';

function killPorts() {
  try {
    execSync('fuser -k 8000/tcp 5173/tcp || true', { stdio: 'ignore' });
  } catch {}
}

async function waitForServer(url: string, timeoutMs = 15000): Promise<boolean> {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      await new Promise((resolve, reject) => {
        const req = http.get(url, (res) => (res.statusCode === 200 ? resolve(true) : reject()));
        req.on('error', reject);
        req.end();
      });
      return true;
    } catch {
      await new Promise((r) => setTimeout(r, 500));
    }
  }
  return false;
}

async function runSmokeTest() {
  killPorts();
  console.log('[E2E Smoke Test] Starting backend process...');

  const apiProc = spawn('.venv/bin/python3', ['-m', 'uvicorn', 'apps.backend.src.main:app', '--port', '8000'], {
    env: { ...process.env, PYTHONPATH: '.' },
  });

  console.log('[E2E Smoke Test] Starting Vite frontend dev server...');
  const frontendProc = spawn('npm', ['--prefix', 'apps/frontend', 'run', 'dev'], {
    env: process.env,
  });

  let browser;
  try {
    const isApiHealthy = await waitForServer('http://127.0.0.1:8000/health');
    console.log(`[E2E Smoke Test] API healthy: ${isApiHealthy}`);

    const isFrontendReady = await waitForServer('http://127.0.0.1:5173');
    console.log(`[E2E Smoke Test] Frontend ready: ${isFrontendReady}`);

    console.log('[E2E Smoke Test] Launching Chrome browser at /usr/bin/google-chrome...');
    browser = await chromium.launch({
      executablePath: '/usr/bin/google-chrome',
      args: ['--no-sandbox', '--disable-setuid-sandbox', '--headless=new'],
    });

    const context = await browser.newContext({ viewport: { width: 1360, height: 900 } });
    const page = await context.newPage();

    console.log('[E2E Smoke Test] Navigating to http://127.0.0.1:5173...');
    await page.goto('http://127.0.0.1:5173');

    // Wait for text and health indicator
    await page.waitForSelector('text=Vision Studio', { timeout: 10000 });
    console.log('[E2E Smoke Test] Verified brand header "Vision Studio".');

    await page.waitForSelector('[data-testid="health-indicator"]', { timeout: 10000 });
    const statusText = await page.textContent('[data-testid="status-text"]');
    console.log(`[E2E Smoke Test] Health status text: "${statusText}"`);

    if (statusText !== 'Backend: Connected') {
      throw new Error(`Expected 'Backend: Connected' but got '${statusText}'`);
    }

    console.log('[E2E Smoke Test] SUCCESS: @critical e2e_app_launches_and_shows_connected_status PASSED cleanly!');
  } finally {
    if (browser) await browser.close();
    apiProc.kill();
    frontendProc.kill();
    killPorts();
  }

}

runSmokeTest().catch((err) => {
  console.error('[E2E Smoke Test FAILED]:', err);
  process.exit(1);
});
