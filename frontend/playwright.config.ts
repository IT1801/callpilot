import { defineConfig, devices } from "@playwright/test";
import { tmpdir } from "node:os";
import { join } from "node:path";

const frontendPort = Number(process.env.E2E_FRONTEND_PORT ?? 3100);
const backendPort = Number(process.env.E2E_BACKEND_PORT ?? 8100);
const frontendOrigin = `http://localhost:${frontendPort}`;
const backendOrigin = `http://localhost:${backendPort}`;
const databaseFile = join(tmpdir(), `callpilot-e2e-${backendPort}.db`);

export const SUPERVISOR_EMAIL = "priya.nair@novabank.example";
export const SUPERVISOR_PASSWORD = "e2e-password-1234";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: frontendOrigin, trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: `rm -f "${databaseFile}" && uv run uvicorn callpilot.app:create_app --factory --port ${backendPort}`,
      cwd: "../backend",
      url: `${backendOrigin}/api/demo/config`,
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        CALLPILOT_PROVIDERS: "fake",
        CALLPILOT_DATABASE_URL: `sqlite:///${databaseFile}`,
        CALLPILOT_ALLOWED_ORIGINS: `${frontendOrigin},http://127.0.0.1:${frontendPort}`,
        CALLPILOT_SEED_PASSWORD: SUPERVISOR_PASSWORD,
      },
    },
    {
      command: `npm run dev -- --port ${frontendPort}`,
      url: `${frontendOrigin}/sign-in`,
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        BACKEND_URL: backendOrigin,
        NEXT_PUBLIC_CALL_SOCKET_URL: `ws://localhost:${backendPort}`,
      },
    },
  ],
});
