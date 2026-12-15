import { chromium, expect } from '@playwright/test';

const origin = process.env.VISIONSTUDIO_WEB_URL ?? 'http://127.0.0.1:8080';
const projectName = 'Release persistence fixture';
const browser = await chromium.launch();

try {
  const page = await browser.newPage();
  const health = await page.request.get(`${origin}/health`);
  await expect(health).toBeOK();
  expect(await health.json()).toMatchObject({ status: 'ok' });

  if (process.argv.includes('--seed')) {
    const created = await page.request.post(`${origin}/api/projects`, {
      data: {
        name: projectName, task_type: 'segmentation', recipe_id: 'medical',
        classes: [{ name: 'Region', color: '#3B82F6' }],
      },
    });
    expect(created.status()).toBe(201);
  }

  await page.goto(origin);
  await expect(page.getByRole('heading', { name: 'Projects', exact: true })).toBeVisible();
  await expect(page.getByText(projectName, { exact: true })).toHaveCount(1);
} finally {
  await browser.close();
}
