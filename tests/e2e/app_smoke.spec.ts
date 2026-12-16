import { test, expect } from '@playwright/test';

test.describe('Vision Studio Shell Smoke Tests', () => {
  test('@critical e2e_app_launches_and_shows_connected_status', async ({ page }) => {
    // Navigate to local frontend shell
    await page.goto('/');

    // Verify title and brand header
    await expect(page).toHaveTitle(/Vision Studio/);

    // Verify navigation items exist in sidebar
    const navigation = page.getByRole('navigation', { name: 'Workspace' });
    for (const name of [
      'Projects', 'Quick start', 'Labeling', 'Dataset doctor', 'Augmentation',
      'Training', 'Inference', 'Runs & models', 'GeoAI map',
    ]) {
      await expect(navigation.getByRole('button', { name, exact: true })).toBeVisible();
    }
    await expect(page.getByRole('button', { name: 'Settings', exact: true })).toBeVisible();

    // Verify health indicator polls backend and shows connected status
    const healthIndicator = page.getByTestId('health-indicator');
    await expect(healthIndicator).toBeVisible();

    const statusText = page.getByTestId('status-text');
    await expect(statusText).toHaveText('Backend: Connected', { timeout: 10000 });
  });
});
