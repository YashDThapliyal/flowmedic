import { defineConfig } from "@playwright/test";

// Runs against the built UI served by the FlowMedic server (make ui-build first; `make ui-test` does both).
export default defineConfig({
  testDir: "tests",
  testIgnore: ["legacy/**"],          // the pre-V3 suite, kept for reference with src/legacy
  timeout: 120_000,
  expect: { timeout: 15_000 },
  workers: 1,
  use: { baseURL: process.env.FM_URL || "http://127.0.0.1:8765", reducedMotion: "reduce" },
  webServer: {
    command: "cd .. && .venv/bin/python -m flowmedic.server --port 8765",
    url: "http://127.0.0.1:8765/api/health",
    reuseExistingServer: true,
    timeout: 60_000,
  },
});
