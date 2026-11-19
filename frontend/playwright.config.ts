import { defineConfig } from "@playwright/test";

// End-to-end test of the complete GUI workflow (Section 19): real frontend and backend, mock provider in test
// mode, an isolated data directory. Run with `npm run e2e` in frontend/ (needs Google Chrome).
const port = Number(process.env.ELAS_E2E_PORT ?? 8767);

export default defineConfig({
  testDir: "../tests/e2e",
  timeout: 900_000,
  expect: { timeout: 30_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  outputDir: "test-results",
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    viewport: { width: 1440, height: 900 },
    channel: "chrome",
    headless: true,
    acceptDownloads: true,
    // small thread footprint: one renderer process, no GPU process, one raster thread
    launchOptions: { args: ["--disable-gpu", "--disable-dev-shm-usage", "--renderer-process-limit=1", "--num-raster-threads=1",
                            "--disable-features=site-per-process,IsolateOrigins,PaintHolding"] },
  },
  webServer: {
    command: "bash ../tests/e2e/serve.sh",
    url: `http://127.0.0.1:${port}/api/health`,
    reuseExistingServer: false,
    timeout: 120_000,
    env: { ELAS_E2E_PORT: String(port) },
  },
});
