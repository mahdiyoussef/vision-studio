import { chromium, expect } from '@playwright/test';

const origin = process.env.VISIONSTUDIO_WEB_URL ?? 'http://127.0.0.1:8080';
const projectName = 'Release persistence fixture';
const browser = await chromium.launch();

try {
  const page = await browser.newPage();
  const health = await page.request.get(`${origin}/health`);
  await expect(health).toBeOK();
  expect(await health.json()).toMatchObject({ status: 'healthy' });

  if (process.argv.includes('--seed')) {
    const login = await page.request.post(`${origin}/api/v1/auth/login`, {
      data: { username: 'admin', password: 'admin' },
    });
    await expect(login).toBeOK();
    const { token } = await login.json();
    const created = await page.request.post(`${origin}/api/v1/projects`, {
      headers: { Authorization: `Bearer ${token}` },
      data: { name: projectName },
    });
    expect(created.status()).toBe(201);
  }

  await page.goto(origin);
  await expect(page.getByRole('heading', { name: 'Projects Dashboard' })).toBeVisible();
  await expect(page.getByRole('heading', { name: projectName })).toHaveCount(1);
} finally {
  await browser.close();
}
