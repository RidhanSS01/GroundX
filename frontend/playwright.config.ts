import { defineConfig } from "@playwright/test";

// End-to-end tests run against a throwaway stack that e2e/stack.mjs builds and removes
// (its own database, collections, Redis db, KB copy, ports and a fake LLM). Uses the installed
// Google Chrome, so no browser download is needed. Run with `npm run e2e`.
export default defineConfig({
  testDir: "./e2e",
  testMatch: /.*\.spec\.ts/,
  globalSetup: "./e2e/global-setup.ts",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  workers: 1,                 // one shared stack; the specs avoid depending on each other's data
  retries: 0,
  reporter: [["list"]],
  use: { channel: "chrome", headless: true, trace: "retain-on-failure", screenshot: "only-on-failure" },
});
