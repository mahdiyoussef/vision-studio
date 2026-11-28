// Real browser test of the geometry panel. CVAT deployment remains a separate acceptance gate.
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { build } from 'esbuild';
import { chromium, expect } from '@playwright/test';

const temporary = await mkdtemp(join(tmpdir(), 'visionstudio-keyboard-browser-'));
let browser;
try {
    const bundle = join(temporary, 'fixture.js');
    await build({
        entryPoints: [fileURLToPath(new URL('./browser-fixture.tsx', import.meta.url))],
        outfile: bundle, bundle: true, platform: 'browser', format: 'iife',
        define: { 'process.env.NODE_ENV': '"production"' },
    });
    const html = join(temporary, 'index.html');
    const script = (await readFile(bundle, 'utf8')).replace(/<\/script/gi, '<\\/script');
    await writeFile(html, `<html lang="en"><title>Keyboard annotation fixture</title><body><div id="root"></div><script>${script}</script></body></html>`);
    browser = await chromium.launch({ headless: true, executablePath: process.env.VISIONSTUDIO_TEST_BROWSER_PATH });
    const page = await browser.newPage();
    page.setDefaultTimeout(5000);
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    await page.addInitScript(() => {
        window.pointerEvents = [];
        for (const name of ['pointerdown', 'mousedown', 'touchstart', 'click']) {
            document.addEventListener(name, (event) => {
                // Enter/Space activation emits a click with detail zero, which is expected.
                if (name !== 'click' || event.detail !== 0) window.pointerEvents.push(name);
            }, true);
        }
    });
    await page.goto(pathToFileURL(html).href);
    await page.locator('section').waitFor({ timeout: 5000 }).catch(async () => {
        throw new Error(`Fixture failed to render: ${JSON.stringify({ errors, body: await page.locator('body').innerText() })}`);
    });

    async function tabTo(locator) {
        await locator.waitFor().catch(async (error) => {
            throw new Error(`${error.message}\n${await page.locator('section').ariaSnapshot()}`);
        });
        for (let index = 0; index < 40; index += 1) {
            if (await locator.evaluate((element) => document.activeElement === element)) return;
            await page.keyboard.press('Tab');
        }
        throw new Error(`Could not reach ${await locator.getAttribute('aria-label') || await locator.textContent()} with Tab`);
    }
    async function activate(name) {
        await tabTo(page.getByRole('button', { name, exact: true }));
        await page.keyboard.press('Enter');
    }
    async function coordinate(axis, value) {
        await tabTo(page.getByLabel(`${axis} coordinate`, { exact: true }));
        await page.keyboard.press('ControlOrMeta+A');
        await page.keyboard.type(String(value));
    }
    async function point(x, y) {
        await coordinate('X', x); await coordinate('Y', y); await activate('Place point');
    }
    const shapes = async () => JSON.parse(await page.getByLabel('Fixture shapes').textContent());
    const crosshair = page.getByRole('group', { name: 'Image crosshair' });
    const status = page.getByRole('region', { name: 'Keyboard annotation' }).getByRole('status');

    await tabTo(page.getByRole('combobox', { name: 'Label', exact: true }));
    await page.keyboard.press('ArrowDown');
    await tabTo(crosshair);
    await page.keyboard.press('Enter');
    await page.keyboard.press('Shift+ArrowRight');
    await page.keyboard.press('Shift+ArrowDown');
    await page.keyboard.press('Enter');
    await activate('Apply annotation');
    await expect(status).toContainText('Annotation applied');
    await expect(page.getByRole('button', { name: 'Apply annotation', exact: true })).toBeFocused();
    expect(await shapes()).toEqual([{ id: 1, labelId: 2, shape: 'rectangle', points: [50, 40, 60, 50], frame: 0 }]);

    await tabTo(page.getByRole('combobox', { name: 'Existing shape', exact: true }));
    await page.keyboard.press('End');
    await coordinate('X', 10); await coordinate('Y', 12);
    await activate('Update point'); await activate('Apply annotation');
    await expect(status).toContainText('Annotation applied');
    expect((await shapes())[0].points).toEqual([10, 12, 60, 50]);

    await tabTo(page.getByRole('combobox', { name: 'Shape', exact: true }));
    await page.keyboard.press('End');
    await point(5, 5); await point(30, 5); await point(20, 40);
    await activate('Apply annotation');
    await expect(status).toContainText('Annotation applied');
    expect((await shapes())[1]).toMatchObject({ id: 2, shape: 'polygon', points: [5, 5, 30, 5, 20, 40] });
    await tabTo(page.getByRole('combobox', { name: 'Existing shape', exact: true }));
    await page.keyboard.press('End');
    await coordinate('X', 7.5); await activate('Update point'); await activate('Apply annotation');
    await expect(status).toContainText('Annotation applied');
    expect((await shapes())[1].points).toEqual([7.5, 5, 30, 5, 20, 40]);
    await activate('Undo annotation');
    await expect(status).toContainText('undone');
    expect((await shapes())[1].points).toEqual([5, 5, 30, 5, 20, 40]);
    await activate('Save frame');
    await expect(status).toContainText('Frame saved');
    await expect(page.getByRole('button', { name: 'Save frame', exact: true })).toBeFocused();
    expect(JSON.parse(await page.getByLabel('Fixture save').textContent()).shapes).toEqual(await shapes());
    await activate('Save and go to next frame');
    await expect(page.getByLabel('Fixture frame')).toHaveText('1');
    await expect(crosshair).toBeFocused();
    expect(JSON.parse(await page.getByLabel('Fixture events').textContent())).toEqual(['save 0', 'save 0', 'next 1']);
    expect(await page.evaluate(() => window.pointerEvents)).toEqual([]);
    expect(errors).toEqual([]);
    console.log(`Keyboard-only box and polygon create, edit, label, undo, save and next passed in ${await browser.version()}.`);
} finally {
    await browser?.close();
    await rm(temporary, { recursive: true, force: true });
}
