import { chromium } from '@playwright/test';
import { spawn, execSync } from 'child_process';
import http from 'http';
import fs from 'fs';
import path from 'path';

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

async function runSprint2E2ETest() {
  killPorts();

  console.log('[Sprint 2 E2E] Starting FastAPI backend process...');
  const apiProc = spawn('.venv/bin/python3', ['-m', 'uvicorn', 'apps.backend.src.main:app', '--port', '8000'], {
    env: { ...process.env, PYTHONPATH: '.' },
  });

  console.log('[Sprint 2 E2E] Starting Vite frontend dev server...');
  const frontendProc = spawn('npm', ['--prefix', 'apps/frontend', 'run', 'dev'], {
    env: process.env,
  });

  let browser;
  try {
    await waitForServer('http://127.0.0.1:8000/health');
    await waitForServer('http://127.0.0.1:5173');

    console.log('[Sprint 2 E2E] Launching Chrome browser...');
    browser = await chromium.launch({
      executablePath: '/usr/bin/google-chrome',
      args: ['--no-sandbox', '--disable-setuid-sandbox', '--headless=new'],
    });

    const page = await browser.newPage({ viewport: { width: 1360, height: 900 } });
    await page.goto('http://127.0.0.1:5173', { waitUntil: 'domcontentloaded' });

    console.log('[Sprint 2 E2E] Creating project for Sprint 2 testing...');
    await page.waitForSelector('[data-testid="btn-create-project-open"]', { timeout: 15000 });
    await page.click('[data-testid="btn-create-project-open"]');

    const uniqueProjName = `Labeling E2E Proj ${Date.now()}`;
    await page.fill('[data-testid="input-project-name"]', uniqueProjName);
    await page.click('[data-testid="btn-next-step"]');

    await page.click('[data-testid="task-type-card-detection"]');
    await page.click('[data-testid="btn-next-step"]');
    await page.click('[data-testid="btn-submit-create-project"]');

    await page.waitForSelector(`text=${uniqueProjName}`, { timeout: 15000 });
    console.log(`[Sprint 2 E2E] Project created: ${uniqueProjName}`);

    // Open Workspace
    const projCard = page.locator(`[data-testid^="project-card-"]:has-text("${uniqueProjName}")`);
    await projCard.locator('button:has-text("Open Workspace")').click();

    console.log('[Sprint 2 E2E] Testing US-020: Image upload & thumbnail display...');
    // Create temp dummy image file
    const tmpImgPath = path.join('/tmp', `e2e_test_img_${Date.now()}.jpg`);
    const dummyJpegHeader = Buffer.from('/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////wgALCAABAAEBAREA/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABPxA=', 'base64');
    fs.writeFileSync(tmpImgPath, dummyJpegHeader);

    // Set file input
    const fileInput = page.locator('[data-testid="input-media-upload"]');
    await fileInput.setInputFiles([tmpImgPath]);

    // Verify thumbnail item appears in left sidebar
    await page.waitForSelector('[data-testid^="media-thumb-"]', { timeout: 15000 });
    console.log('[Sprint 2 E2E] SUCCESS: Image uploaded and displayed in media sidebar grid.');

    console.log('[Sprint 2 E2E] Testing US-023: Export Dataset modal & YOLO package format...');
    await page.click('[data-testid="btn-open-export"]');
    await page.click('[data-testid="export-format-yolo"]');

    const [download] = await Promise.all([
      page.waitForEvent('download'),
      page.click('[data-testid="btn-confirm-export"]'),
    ]);

    const downloadPath = await download.path();
    console.log(`[Sprint 2 E2E] Downloaded file path: ${downloadPath}`);
    console.log('[Sprint 2 E2E] SUCCESS: YOLO dataset export zip package generated and downloaded.');

    console.log('[Sprint 2 E2E] ALL SPRINT 2 E2E TESTS PASSED CLEANLY!');

    // Cleanup temp img
    if (fs.existsSync(tmpImgPath)) fs.unlinkSync(tmpImgPath);
  } finally {
    if (browser) await browser.close();
    apiProc.kill();
    frontendProc.kill();
    killPorts();
  }
}

runSprint2E2ETest().catch((err) => {
  console.error('[Sprint 2 E2E FAILED]:', err);
  killPorts();
  process.exit(1);
});
