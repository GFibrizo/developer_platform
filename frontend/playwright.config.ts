import { defineConfig } from "@playwright/test";

const live = !!process.env.LOCAL_PORTAL;
export default defineConfig({
  outputDir: live ? "test-results/live" : "test-results/demo",
  testDir: "./e2e",
  testMatch: live
    ? ["home.spec.ts", "local.spec.ts", "imports.spec.ts"]
    : "demo.spec.ts",
  workers: 1,
  use: {
    baseURL: process.env.LOCAL_PORTAL || "http://127.0.0.1:3100",
    trace: "retain-on-failure",
  },
  webServer: live
    ? undefined
    : [
        {
          command:
            "cd ../backend && .venv/bin/python -m uvicorn developer_platform.api:app --host 127.0.0.1 --port 8100",
          url: "http://127.0.0.1:8100/v1/demo",
        },
        { command: "npm start -- --port 3100", url: "http://127.0.0.1:3100" },
      ],
});
