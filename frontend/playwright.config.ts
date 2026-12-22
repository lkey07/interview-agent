import { defineConfig, devices } from '@playwright/test';

const PORT = 3100;
const BACKEND_PORT = 8100;
process.env.E2E_BACKEND_PORT = String(BACKEND_PORT);

// Runs the built app (`npm run build` first) against the stub backend of e2e/backend.ts.
export default defineConfig({
  testDir: 'e2e',
  testMatch: '*.e2e.ts',
  globalSetup: './e2e/backend.ts',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [['github'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: `http://localhost:${PORT}`,
    trace: 'retain-on-failure',
    locale: 'vi-VN',
    // The interview room is then a picture: drawing it in 3D without a graphics card slows every test.
    contextOptions: { reducedMotion: 'reduce' },
  },
  projects: [
    { name: 'desktop', use: devices['Desktop Chrome'] },
    { name: 'phone', use: devices['Pixel 7'] },
  ],
  webServer: {
    command: `npm run start -- --port ${PORT}`,
    url: `http://localhost:${PORT}/login`,
    env: { BACKEND_API_URL: `http://127.0.0.1:${BACKEND_PORT}` },
    reuseExistingServer: !process.env.CI,
  },
});
