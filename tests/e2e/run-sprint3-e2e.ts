import { chromium } from '@playwright/test';
import { spawn, execSync } from 'child_process';
import http from 'http';

function killPorts() {
  try {
    execSync('fuser -k 8000/tcp 5173/tcp || true', { stdio: 'ignore' });
  } catch {}
}

async function waitForServer(url: string, timeoutMs = 20000): Promise<boolean> {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      await new Promise<void>((resolve, reject) => {
        const req = http.get(url, (res) => (res.statusCode === 200 ? resolve() : reject()));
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

async function runSprint3E2ETest() {
  killPorts();

  console.log('[Sprint 3 E2E] Starting FastAPI backend process...');
  const apiProc = spawn('.venv/bin/python3', ['-m', 'uvicorn', 'apps.backend.src.main:app', '--port', '8000'], {
    env: { ...process.env, PYTHONPATH: '.' },
  });

  console.log('[Sprint 3 E2E] Starting Vite frontend dev server...');
  const frontendProc = spawn('npm', ['--prefix', 'apps/frontend', 'run', 'dev'], {
    env: process.env,
  });

  let browser;
  try {
    await waitForServer('http://127.0.0.1:8000/health');
    await waitForServer('http://127.0.0.1:5173');

    console.log('[Sprint 3 E2E] Launching Chrome browser...');
    browser = await chromium.launch({
      executablePath: '/usr/bin/google-chrome',
      args: ['--no-sandbox', '--disable-setuid-sandbox', '--headless=new'],
    });

    const page = await browser.newPage({ viewport: { width: 1360, height: 900 } });
    await page.goto('http://127.0.0.1:5173', { waitUntil: 'domcontentloaded' });

    console.log('[Sprint 3 E2E] Navigating to Augmentation Studio tab...');
    await page.click('[data-testid="nav-item-augmentation"]');


    console.log('[Sprint 3 E2E] Testing US-031: Live before/after preview & transformed bbox overlay...');
    await page.waitForSelector('[data-testid="transformed-preview-panel"]', { timeout: 15000 });
    await page.waitForSelector('[data-testid="transformed-img"]', { timeout: 15000 });
    await page.waitForSelector('[data-testid="tx-bbox-0"]', { timeout: 15000 });
    console.log('[Sprint 3 E2E] SUCCESS: Transformed preview image & mirrored bounding box overlay rendered.');

    console.log('[Sprint 3 E2E] Testing US-030: Add transform step from catalog...');
    await page.click('[data-testid="btn-add-transform-RandomRotate90"]');
    await page.waitForSelector('text=RandomRotate90', { timeout: 10000 });
    console.log('[Sprint 3 E2E] SUCCESS: Added RandomRotate90 transform step to active pipeline.');

    console.log('[Sprint 3 E2E] ALL SPRINT 3 E2E TESTS PASSED CLEANLY!');
  } finally {
    if (browser) await browser.close();
    apiProc.kill();
    frontendProc.kill();
    killPorts();
  }
}

runSprint3E2ETest().catch((err) => {
  console.error('[Sprint 3 E2E FAILED]:', err);
  killPorts();
  process.exit(1);
});
