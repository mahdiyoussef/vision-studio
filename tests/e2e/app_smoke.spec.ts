import { test, expect } from '@playwright/test';

test.describe('CV Studio Shell Smoke Tests', () => {
  test('@critical e2e_app_launches_and_shows_connected_status', async ({ page }) => {
    // Navigate to local frontend shell
    await page.goto('http://127.0.0.1:5173');

    // Verify title and brand header
    await expect(page.locator('text=CV Studio')).toBeVisible();

    // Verify navigation items exist in sidebar
    await expect(page.locator('button:has-text("Projects")')).toBeVisible();
    await expect(page.locator('button:has-text("Labeling Studio")')).toBeVisible();
    await expect(page.locator('button:has-text("Augmentation")')).toBeVisible();
    await expect(page.locator('button:has-text("Training Console")')).toBeVisible();
    await expect(page.locator('button:has-text("Inference Playground")')).toBeVisible();
    await expect(page.locator('button:has-text("MLOps & Explorer")')).toBeVisible();

    // Verify health indicator polls backend and shows connected status
    const healthIndicator = page.getByTestId('health-indicator');
    await expect(healthIndicator).toBeVisible();

    const statusText = page.getByTestId('status-text');
    await expect(statusText).toHaveText('Backend: Connected', { timeout: 10000 });
  });
});
