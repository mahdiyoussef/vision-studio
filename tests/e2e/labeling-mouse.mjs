import { mkdtemp, rm, readFile } from 'node:fs/promises';
import { resolve, dirname, join } from 'node:path';
import { tmpdir } from 'node:os';
import { _electron as electron, expect } from '@playwright/test';

if (!process.argv[2]) throw new Error('Pass the packaged VisionStudio executable.');
const executable = resolve(process.argv[2]);
const profile = await mkdtemp(join(tmpdir(), 'visionstudio-mouse-labeling-'));
let desktop;

try {
  desktop = await electron.launch({
    executablePath: executable, cwd: dirname(executable), chromiumSandbox: true,
    args: [`--user-data-dir=${profile}`],
  });
  const page = await desktop.firstWindow();
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await expect(page.getByTestId('status-text')).toHaveText('Backend: Connected', { timeout: 15000 });
  await expect(page).toHaveTitle('Vision Studio');

  const mediaId = await page.evaluate(async () => {
    const projectResponse = await fetch('/projects', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: 'Mouse labeling QA', task_type: 'detection', classes: [{ name: 'Object' }, { name: 'Landmark' }] }),
    });
    if (!projectResponse.ok) throw new Error(await projectResponse.text());
    const project = await projectResponse.json();
    const frame = document.createElement('canvas');
    frame.width = 320;
    frame.height = 240;
    const picture = frame.getContext('2d');
    picture.fillStyle = '#7f858a';
    picture.fillRect(0, 0, 320, 240);
    picture.fillStyle = '#fff8ef';
    picture.fillRect(20, 20, 145, 120);
    // Match the class color so paint-only-on-color regressions are observable.
    picture.fillStyle = '#3b82f6';
    picture.fillRect(190, 120, 130, 120);
    const files = new FormData();
    files.append('files', await new Promise((complete) => frame.toBlob(complete)), 'mouse-fixture.png');
    const response = await fetch(`/projects/${project.id}/media`, { method: 'POST', body: files });
    if (!response.ok) throw new Error(await response.text());
    return (await response.json()).media_assets[0].id;
  });
  await page.getByRole('button', { name: 'Refresh', exact: true }).click();
  await page.getByRole('button', { name: 'Open Workspace' }).click();
  const canvas = page.getByTestId('annotation-stage');
  const choose = (name) => page.getByTestId(`tool-${name}`).click();
  const save = page.getByTestId('btn-save-annotations');
  await expect(canvas).toHaveAttribute('data-image-ready', 'true');
  await expect(save).toBeEnabled();

  async function position(x, y) {
    return canvas.evaluate((element, { x, y }) => {
      const box = element.getBoundingClientRect();
      const scale = Number(element.dataset.imageScale);
      return [box.left + Number(element.dataset.imageX) + x * scale,
              box.top + Number(element.dataset.imageY) + y * scale];
    }, { x, y });
  }
  async function click(x, y) { await page.mouse.click(...await position(x, y)); }
  async function doubleClick(x, y) { await page.mouse.dblclick(...await position(x, y)); }
  async function drag(x, y, targetX, targetY) {
    await page.mouse.move(...await position(x, y));
    await page.mouse.down();
    await page.mouse.move(...await position(targetX, targetY), { steps: 8 });
    await page.mouse.up();
  }

  async function hasContrastAt(x, y) {
    return canvas.evaluate((element, { x, y }) => {
      const surface = element.querySelector('canvas');
      const rectangle = surface.getBoundingClientRect();
      const scale = Number(element.dataset.imageScale);
      const pixelX = (Number(element.dataset.imageX) + x * scale) * surface.width / rectangle.width;
      const pixelY = (Number(element.dataset.imageY) + y * scale) * surface.height / rectangle.height;
      const pixels = surface.getContext('2d').getImageData(Math.round(pixelX) - 6, Math.round(pixelY) - 6, 13, 13).data;
      let light = false;
      let dark = false;
      for (let index = 0; index < pixels.length; index += 4) {
        light ||= Math.min(pixels[index], pixels[index + 1], pixels[index + 2]) > 230;
        dark ||= Math.max(pixels[index], pixels[index + 1], pixels[index + 2]) < 35;
      }
      return { light, dark };
    }, { x, y });
  }

  await choose('polygon');
  await click(25, 25);
  await click(135, 25);
  await expect.poll(() => hasContrastAt(80, 25)).toEqual({ light: true, dark: true });
  await click(85, 112);
  await expect(save).toBeDisabled();
  await page.getByRole('button', { name: 'Finish shape' }).click();
  await expect(save).toBeEnabled();
  await expect.poll(() => hasContrastAt(80, 25)).toEqual({ light: true, dark: true });

  await click(175, 25);
  await click(245, 25);
  await doubleClick(210, 90);
  await expect(save).toBeEnabled();

  await click(260, 30);
  await click(300, 35);
  await click(285, 80);
  await click(260, 30);
  await expect(save).toBeEnabled();

  await click(12, 65);
  await click(48, 66);
  await click(30, 105);
  await page.keyboard.press('Enter');
  await expect(save).toBeEnabled();

  await click(10, 110);
  await click(25, 115);
  await page.getByRole('button', { name: 'Undo last point' }).click();
  await expect(page.getByRole('button', { name: 'Cancel shape' })).toBeVisible();
  await page.getByRole('button', { name: 'Cancel shape' }).click();
  await expect(page.getByRole('button', { name: 'Finish shape' })).toHaveCount(0);

  await choose('box');
  await drag(20, 130, 78, 175);
  await choose('circle');
  await drag(145, 160, 175, 160);
  await choose('point');
  await click(230, 130);
  await choose('line');
  expect(await hasContrastAt(235, 150)).toEqual({ light: false, dark: false });
  await page.mouse.move(...await position(210, 150));
  await page.mouse.down();
  await page.mouse.move(...await position(272, 150), { steps: 8 });
  await expect.poll(() => hasContrastAt(235, 150)).toEqual({ light: true, dark: true });
  await page.mouse.up();
  await expect.poll(() => hasContrastAt(235, 150)).toEqual({ light: true, dark: true });
  await click(203, 170);
  await page.mouse.move(...await position(271, 170));
  await expect.poll(() => hasContrastAt(240, 170)).toEqual({ light: true, dark: true });
  await click(271, 170);
  await expect.poll(() => hasContrastAt(240, 170)).toEqual({ light: true, dark: true });
  await choose('polyline');
  await click(198, 188);
  await click(237, 208);
  await doubleClick(271, 185);

  await choose('select');
  await click(85, 50);
  await expect(page.getByRole('combobox', { name: 'Shape class' })).toBeVisible();
  await drag(25, 25, 32, 30);
  await expect(page.getByRole('button', { name: 'Remove vertex' })).toBeDisabled();
  await doubleClick(85, 28);
  const remove = page.getByRole('button', { name: 'Remove vertex' });
  await expect(remove).toBeEnabled();
  await remove.click();
  await drag(84, 60, 89, 63);
  await page.getByRole('combobox', { name: 'Shape class' }).selectOption({ label: 'Landmark' });
  await page.getByRole('button', { name: 'Zoom in' }).click();
  await choose('pan');
  const beforePan = Number(await canvas.getAttribute('data-image-x'));
  await drag(140, 95, 150, 100);
  expect(Number(await canvas.getAttribute('data-image-x'))).toBeGreaterThan(beforePan);
  await page.getByRole('button', { name: 'Fit image' }).click();

  await save.click();
  await expect(page.getByText('Annotations saved.', { exact: true })).toBeVisible();
  const saved = await page.evaluate((id) => fetch(`/media/${id}/annotations`).then((result) => result.json()), mediaId);
  expect(saved.map((shape) => shape.annotation_type).sort()).toEqual([
    'box', 'circle', 'line', 'line', 'point', 'polygon', 'polygon', 'polygon', 'polygon', 'polyline',
  ]);
  const edited = saved.find((shape) => shape.annotation_type === 'polygon' && shape.bbox.x > 30 && shape.bbox.x < 100);
  const moved = [[37, 33], [140, 28], [90, 115]];
  expect(edited.coordinates.points).toHaveLength(moved.length);
  edited.coordinates.points.forEach(([x, y], index) => {
    expect(Math.hypot(x - moved[index][0], y - moved[index][1])).toBeLessThan(1.5);
  });
  const exportPath = join(profile, 'mouse-fixture.json');
  await desktop.evaluate(({ BrowserWindow }, output) => {
    const window = BrowserWindow.getAllWindows()[0];
    window.webContents.session.once('will-download', (_event, item) => {
      globalThis.mouseLabelingDownload = { filename: item.getFilename(), state: 'started' };
      item.setSavePath(output);
      item.once('done', (_done, state) => { globalThis.mouseLabelingDownload.state = state; });
    });
  }, exportPath);
  await page.getByRole('button', { name: 'LabelMe JSON' }).click();
  await expect.poll(() => desktop.evaluate(() => globalThis.mouseLabelingDownload), { timeout: 10000 }).toEqual({
    filename: 'mouse-fixture.json', state: 'completed',
  });
  const document = JSON.parse(await readFile(exportPath, 'utf-8'));
  expect(document.shapes).toHaveLength(10);
  expect(document.shapes.some((shape) => shape.shape_type === 'polygon' && shape.label === 'Landmark')).toBe(true);
  await page.getByTestId('nav-item-projects').click();
  await page.getByRole('button', { name: 'Open Workspace' }).click();
  await expect(page.getByTestId(`media-thumb-${mediaId}`)).toContainText('Labeled');
  await expect(page.getByRole('button', { name: 'LabelMe JSON' })).toBeEnabled();
  await expect.poll(() => hasContrastAt(235, 150)).toEqual({ light: true, dark: true });
  if (process.env.VISIONSTUDIO_LABELING_CAPTURE) await page.screenshot({ path: process.env.VISIONSTUDIO_LABELING_CAPTURE });
  expect(errors).toEqual([]);
  console.log('On-image contrast, click and drag drawing, polygon finish gestures, API reload, and LabelMe export passed.');
} finally {
  await desktop?.close();
  await rm(profile, { recursive: true, force: true });
}
