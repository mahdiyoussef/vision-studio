import { expect, test } from '@playwright/test';
import { randomUUID } from 'node:crypto';
import { readCatalog } from './catalog';

test('project CRUD is saved and rendered from the backend across reloads', async ({ page, request }) => {
  const name = `Browser QA ${randomUUID()}`;
  const className = 'Region α';
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('console', (message) => {
    if (message.type() === 'error' || message.type() === 'warning') errors.push(message.text());
  });

  try {
    await page.goto('/');
    await expect(page.getByRole('heading', { name: 'Projects', exact: true })).toBeVisible();
    await expect(page.getByRole('heading', { name: /Create your first imagery project/i })).toBeVisible();
    const initial = await request.get('/api/projects');
    await expect(initial).toBeOK();
    expect(await initial.json()).toEqual([]);
    await expect(page.getByRole('heading', { level: 3, name })).toHaveCount(0);
    await page.getByRole('button', { name: 'Create Project', exact: true }).click();
    const wizard = page.getByRole('dialog', { name: 'Create New CV Project' });
    await wizard.getByRole('textbox', { name: /Project Name/ }).fill(name);
    await wizard.getByRole('button', { name: 'Next' }).click();
    await wizard.getByRole('button', { name: /Object Detection/ }).click();
    await wizard.getByRole('button', { name: 'Next' }).click();
    await wizard.getByRole('textbox', { name: 'New class name' }).fill(className);
    await wizard.getByRole('button', { name: 'Add Class' }).click();
    const pending = page.waitForResponse((response) => response.request().method() === 'POST' &&
      new URL(response.url()).pathname === '/api/projects');
    await wizard.getByRole('button', { name: 'Create Project', exact: true }).click();
    const response = await pending;
    expect(response.status()).toBe(201);
    const project = await response.json();

    await page.reload();
    const projectCard = page.getByTestId(`project-card-${project.id}`);
    await expect(projectCard.getByRole('heading', { name: project.name })).toBeVisible();
    await expect(projectCard.getByRole('list', { name: 'Label classes' })).toContainText(project.classes[0].name);
    await expect(projectCard).toContainText(`${project.media_count} images`);
    expect(readCatalog('SELECT name FROM projects WHERE id = ?', project.id)).toEqual([{ name }]);

    await projectCard.getByRole('button', { name: 'Open Workspace' }).click();
    await page.getByRole('button', { name: 'Settings', exact: true }).click();
    const maintenance = page.getByRole('region', { name: 'Project maintenance' });
    await maintenance.getByRole('textbox', { name: 'Project name' }).fill(`${name} renamed`);
    await maintenance.getByRole('button', { name: 'Save project details' }).click();
    await expect(maintenance.getByText('Project details saved.')).toBeVisible();
    const updated = await request.get(`/api/projects/${project.id}`);
    expect((await updated.json()).name).toBe(`${name} renamed`);
    expect(readCatalog('SELECT name FROM projects WHERE id = ?', project.id)).toEqual([{ name: `${name} renamed` }]);

    await page.reload();
    await expect(projectCard.getByRole('heading', { name: `${name} renamed` })).toBeVisible();
    await projectCard.getByRole('button', { name: `Delete ${name} renamed` }).click();
    await page.getByRole('dialog', { name: 'Delete Project' }).getByRole('button', { name: 'Delete Project' }).click();
    await expect(projectCard).toHaveCount(0);
    await page.reload();
    await expect(page.getByRole('heading', { name: /Create your first imagery project/i })).toBeVisible();
    expect((await request.get(`/api/projects/${project.id}`)).status()).toBe(404);
    expect(readCatalog('SELECT id FROM projects WHERE id = ?', project.id)).toEqual([]);
    expect(errors).toEqual([]);
  } finally {
    const rows = readCatalog<{ id: string }>('SELECT id FROM projects WHERE name IN (?, ?)', name, `${name} renamed`);
    for (const row of rows) await request.delete(`/api/projects/${row.id}`);
  }
});

test('empty projects, keyboard navigation, connection failure and recovery', async ({ page, context }) => {
  await page.goto('/');
  const empty = page.getByRole('heading', { name: /Create your first imagery project/i });
  await expect(empty).toBeVisible();
  const skip = page.getByRole('link', { name: 'Skip to workspace' });
  await page.keyboard.press('Tab');
  await expect(skip).toBeFocused();

  for (const width of [390, 768, 1360]) {
    await page.setViewportSize({ width, height: 900 });
    await expect(empty).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  }

  await context.setOffline(true);
  await page.getByRole('button', { name: 'Refresh' }).click();
  await expect(page.getByRole('alert')).toContainText(/could not reach the backend/i);
  await expect(empty).toHaveCount(0);
  await context.setOffline(false);
  await page.getByRole('button', { name: 'Refresh' }).click();
  await expect(page.getByRole('alert')).toHaveCount(0);
  await expect(empty).toBeVisible();
});

test('Projects and Create Project modal pass an automated accessibility scan', async ({ page }) => {
  const axePath = process.env.VISION_QA_AXE;
  test.skip(!axePath, 'Set VISION_QA_AXE to a local axe-core bundle.');
  await page.goto('/');
  await expect(page.getByRole('heading', { name: /Create your first imagery project/i })).toBeVisible();
  await page.addScriptTag({ path: axePath! });
  const scan = async () => page.evaluate(async () => {
    const { violations } = await (window as any).axe.run({
      runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] },
    });
    return violations.map(({ id, impact, nodes }: any) => ({ id, impact, targets: nodes.map(({ target }: any) => target) }));
  });
  const projectViolations = await scan();
  await page.getByRole('button', { name: 'Create Project', exact: true }).click();
  await expect(page.getByRole('dialog')).toBeVisible();
  expect({ projects: projectViolations, createProject: await scan() }).toEqual({ projects: [], createProject: [] });
});
