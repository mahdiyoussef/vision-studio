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

async function runSprint1E2ETest() {
  killPorts();
  console.log('[Sprint 1 E2E] Starting FastAPI backend process...');

  const apiProc = spawn('.venv/bin/python3', ['-m', 'uvicorn', 'apps.backend.src.main:app', '--port', '8000'], {
    env: { ...process.env, PYTHONPATH: '.' },
  });

  apiProc.stdout?.on('data', (d) => console.log(`[API stdout]: ${d.toString().trim()}`));
  apiProc.stderr?.on('data', (d) => console.error(`[API stderr]: ${d.toString().trim()}`));

  console.log('[Sprint 1 E2E] Starting Vite frontend dev server...');
  const frontendProc = spawn('npm', ['--prefix', 'apps/frontend', 'run', 'dev'], {
    env: process.env,
  });

  frontendProc.stdout?.on('data', (d) => console.log(`[Vite stdout]: ${d.toString().trim()}`));
  frontendProc.stderr?.on('data', (d) => console.error(`[Vite stderr]: ${d.toString().trim()}`));

  let browser;
  try {
    const isApiUp = await waitForServer('http://127.0.0.1:8000/health');
    console.log(`[Sprint 1 E2E] Backend API server up: ${isApiUp}`);

    const isFrontendUp = await waitForServer('http://127.0.0.1:5173');
    console.log(`[Sprint 1 E2E] Frontend Vite server up: ${isFrontendUp}`);

    console.log('[Sprint 1 E2E] Launching Chrome browser...');
    browser = await chromium.launch({
      executablePath: '/usr/bin/google-chrome',
      args: ['--no-sandbox', '--disable-setuid-sandbox', '--headless=new'],
    });

    const page = await browser.newPage({ viewport: { width: 1360, height: 900 } });

    page.on('console', (msg) => console.log(`[Browser console ${msg.type()}]: ${msg.text()}`));
    page.on('pageerror', (err) => console.error(`[Browser pageerror]: ${err.message}`));

    console.log('[Sprint 1 E2E] Navigating to http://127.0.0.1:5173...');
    await page.goto('http://127.0.0.1:5173', { waitUntil: 'domcontentloaded' });

    console.log('[Sprint 1 E2E] Waiting for Create Project button...');
    await page.waitForSelector('[data-testid="btn-create-project-open"]', { timeout: 15000 });

    console.log('[Sprint 1 E2E] Testing US-010: Create project end-to-end...');
    await page.click('[data-testid="btn-create-project-open"]');

    // Step 1: Project Details
    const uniqueProjName = `E2E Detection Proj ${Date.now()}`;
    await page.fill('[data-testid="input-project-name"]', uniqueProjName);
    await page.fill('[data-testid="input-project-description"]', 'E2E test description');
    await page.click('[data-testid="btn-next-step"]');

    // Step 2: Select Task Type (detection)
    await page.click('[data-testid="task-type-card-detection"]');
    await page.click('[data-testid="btn-next-step"]');

    // Step 3: Class Schema -> Submit Final
    await page.click('[data-testid="btn-submit-create-project"]');

    // Verify created project appears in dashboard grid
    await page.waitForSelector(`text=${uniqueProjName}`, { timeout: 15000 });
    console.log(`[Sprint 1 E2E] SUCCESS: Project "${uniqueProjName}" created and displayed on dashboard.`);

    console.log('[Sprint 1 E2E] Testing US-011: Delete project end-to-end...');
    // Locate card and delete button for the created project
    const projCard = page.locator(`[data-testid^="project-card-"]:has-text("${uniqueProjName}")`);
    const deleteBtn = projCard.locator('[data-testid^="btn-delete-project-"]');
    await deleteBtn.click();

    // Confirm deletion in modal
    await page.click('[data-testid="btn-confirm-delete-project"]');

    // Verify project disappears from dashboard grid
    await page.waitForSelector(`text=${uniqueProjName}`, { state: 'detached', timeout: 15000 });
    console.log(`[Sprint 1 E2E] SUCCESS: Project "${uniqueProjName}" deleted cleanly from dashboard.`);

    console.log('[Sprint 1 E2E] ALL SPRINT 1 E2E TESTS PASSED CLEANLY!');
  } finally {
    if (browser) await browser.close();
    apiProc.kill();
    frontendProc.kill();
    killPorts();
  }

}

runSprint1E2ETest().catch((err) => {
  console.error('[Sprint 1 E2E FAILED]:', err);
  process.exit(1);
});
