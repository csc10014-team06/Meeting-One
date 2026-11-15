import { defineConfig } from "@playwright/test";

// One end-to-end flow against the real backend with the fake pipeline (technical plan, "Testing and quality").
// Runs locally with the installed Edge (no browser download): npm run e2e. Not part of CI yet.
const port = process.env.E2E_PORT || "8800";

export default defineConfig({
  testDir: "e2e",
  timeout: 180_000,
  expect: { timeout: 15_000 },
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    channel: process.env.E2E_CHANNEL || "msedge",
    // Chromium's fake microphone + no permission prompt: the voice-sample recorder really records
    launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"] },
    permissions: ["microphone"],
    locale: "vi-VN",
    trace: "retain-on-failure",
  },
  webServer: {
    command: "node e2e/server.mjs",
    url: `http://127.0.0.1:${port}/api/v1/health`,
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
