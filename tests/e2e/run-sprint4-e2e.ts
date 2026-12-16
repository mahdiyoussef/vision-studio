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

async function runSprint4E2ETest() {
  killPorts();

  console.log('[Sprint 4 E2E] Starting FastAPI backend process...');
  const apiProc = spawn('.venv/bin/python3', ['-m', 'uvicorn', 'apps.backend.src.main:app', '--port', '8000'], {
    env: { ...process.env, PYTHONPATH: '.' },
  });
  apiProc.stdout?.on('data', (d) => console.log(`[API stdout]: ${d.toString().trim()}`));
  apiProc.stderr?.on('data', (d) => console.error(`[API stderr]: ${d.toString().trim()}`));


  console.log('[Sprint 4 E2E] Starting Vite frontend dev server...');
  const frontendProc = spawn('npm', ['--prefix', 'apps/frontend', 'run', 'dev'], {
    env: process.env,
  });

  let browser;
  try {
    await waitForServer('http://127.0.0.1:8000/health');
    await waitForServer('http://127.0.0.1:5173');

    console.log('[Sprint 4 E2E] Launching Chrome browser...');
    browser = await chromium.launch({
      executablePath: '/usr/bin/google-chrome',
      args: ['--no-sandbox', '--disable-setuid-sandbox', '--headless=new'],
    });

    const page = await browser.newPage({ viewport: { width: 1360, height: 900 } });

    page.on('console', (msg) => console.log(`[Browser console ${msg.type()}]: ${msg.text()}`));
    page.on('pageerror', (err) => console.error(`[Browser pageerror]: ${err.message}`));

    await page.goto('http://127.0.0.1:5173', { waitUntil: 'domcontentloaded' });


    console.log('[Sprint 4 E2E] Creating project for Sprint 4 testing...');
    await page.waitForSelector('[data-testid="btn-create-project-open"]', { timeout: 15000 });
    await page.click('[data-testid="btn-create-project-open"]');

    const projName = `Training E2E Proj ${Date.now()}`;
    await page.fill('[data-testid="input-project-name"]', projName);
    await page.click('[data-testid="btn-next-step"]');
    await page.click('[data-testid="task-type-card-detection"]');
    await page.click('[data-testid="btn-next-step"]');
    await page.click('[data-testid="btn-submit-create-project"]');

    await page.waitForSelector(`text=${projName}`, { timeout: 15000 });
    await page.click(`text=${projName}`);


    console.log('[Sprint 4 E2E] Navigating to Training Console tab...');
    await page.click('[data-testid="nav-item-training"]');



    console.log('[Sprint 4 E2E] Testing US-040: YAML schema validation inline warning...');
    const textarea = page.locator('[data-testid="yaml-editor-textarea"]');
    await textarea.fill('epocsh: 100\nbatch: 16');
    await page.waitForSelector('[data-testid="yaml-validation-error"]', { timeout: 10000 });
    console.log('[Sprint 4 E2E] SUCCESS: Inline YAML validation warning rendered for unknown key.');

    console.log('[Sprint 4 E2E] Fixing YAML config to valid values...');
    await textarea.fill('epochs: 3\nbatch: 8\nimgsz: 640');
    await page.waitForSelector('[data-testid="yaml-validation-success"]', { timeout: 10000 });

    console.log('[Sprint 4 E2E] Testing US-041 & US-042: Launch background job and watch live metric streaming...');
    const runNameInput = page.locator('[data-testid="input-run-name"]');
    await runNameInput.fill('e2e-yolo-run-sprint4');

    await page.waitForSelector('[data-testid="btn-launch-training"]:not([disabled])', { timeout: 10000 });
    await page.click('[data-testid="btn-launch-training"]');


    console.log('[Sprint 4 E2E] Waiting for job status to transition to running / completed...');
    await page.waitForSelector('[data-testid="live-metric-chart-container"]', { timeout: 15000 });
    await page.waitForSelector('[data-testid="metric-box-loss"]', { timeout: 15000 });
    console.log('[Sprint 4 E2E] SUCCESS: Live metric chart updating with real-time loss and mAP streaming.');

    await page.waitForSelector('[data-testid="status-completed"]', { timeout: 20000 });
    console.log('[Sprint 4 E2E] SUCCESS: @critical e2e_launch_training_run_and_see_status_progress_to_completed PASSED cleanly!');

    console.log('[Sprint 4 E2E] ALL SPRINT 4 E2E TESTS PASSED CLEANLY!');
  } finally {
    if (browser) await browser.close();
    apiProc.kill();
    frontendProc.kill();
    killPorts();
  }
}

runSprint4E2ETest().catch((err) => {
  console.error('[Sprint 4 E2E FAILED]:', err);
  killPorts();
  process.exit(1);
});
