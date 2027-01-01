// The web trial, tested as it is published: built (`npm run build:trial`), under the address
// it has on GitHub Pages, with no gateway anywhere.  npm run test:trial
import { defineConfig, devices } from '@playwright/test';

const PORT = 5195;
export const ADDRESS = `http://localhost:${PORT}/patent-oa-assistant/`;

export default defineConfig({
  testDir: './tests/trial',
  timeout: 60_000,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  workers: process.env.CI ? undefined : 2,
  reporter: process.env.CI ? [['github'], ['list']] : 'list',
  use: { baseURL: ADDRESS, trace: 'on-first-retry', screenshot: 'only-on-failure' },
  projects: [
    {
      name: 'desktop',
      use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } },
    },
    { name: 'mobile', use: { ...devices['Pixel 5'], viewport: { width: 375, height: 812 } } },
  ],
  webServer: {
    command: `npm run build:trial && npx vite preview --mode trial --outDir dist-trial --port ${PORT} --strictPort`,
    url: ADDRESS,
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
