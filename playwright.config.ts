import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests/browser",
  fullyParallel: false,
  workers: 1,
  use: {
    baseURL: process.env.DEVMIND_BASE_URL ?? "http://127.0.0.1:3000",
    browserName: "chromium",
    channel: process.env.DEVMIND_BROWSER_CHANNEL || undefined,
    trace: "retain-on-failure",
  },
});
