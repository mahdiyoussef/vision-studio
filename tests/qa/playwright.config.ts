import { defineConfig } from '@playwright/test';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

if (!process.env.VISION_QA_URL || !process.env.VISION_QA_DB) {
  throw new Error('Run this suite through node tests/qa/run.mjs so it gets an isolated backend and database.');
}

export default defineConfig({
  testDir: '.',
  testMatch: '*.spec.ts',
  workers: 1,
  retries: 0,
  forbidOnly: true,
  timeout: 45_000,
  outputDir: join(tmpdir(), 'vision-studio-qa-artifacts'),
  use: {
    baseURL: process.env.VISION_QA_URL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'api', testMatch: 'studio-api.spec.ts' },
    ...(['chromium', 'firefox', 'webkit'] as const).map((browserName) => ({
      name: browserName,
      testMatch: 'studio-browser.spec.ts',
      use: { browserName },
    })),
  ],
});
