import { defineConfig, devices } from "@playwright/test";

function loopbackPort(origin: string) {
  const url = new URL(origin);
  if (
    url.origin !== origin ||
    url.hostname !== "127.0.0.1" ||
    url.protocol !== "http:" ||
    !url.port
  ) {
    throw new Error(
      "Playwright servers require loopback HTTP origins with ports.",
    );
  }
  return url.port;
}

const frontendPort = loopbackPort(
  process.env.FINFETCH_APP_ORIGIN ?? "http://127.0.0.1:3100",
);
const backendPort = loopbackPort(
  process.env.FINFETCH_BACKEND_ORIGIN ?? "http://127.0.0.1:8100",
);
const frontend = `http://127.0.0.1:${frontendPort}`;
const backend = `http://127.0.0.1:${backendPort}`;

export default defineConfig({
  testDir: "tests/e2e",
  forbidOnly: Boolean(process.env.CI),
  use: { baseURL: frontend },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      cwd: "../backend",
      env: {
        FINFETCH_APP_ENV: "test",
        FINFETCH_AUTH_FIXTURES: "true",
        FINFETCH_AI_FIXTURES: "true",
        FINFETCH_GEMINI_PROBE_ENABLED: "false",
      },
      command: `uv run --locked uvicorn finfetch.main:create_app --factory --host 127.0.0.1 --port ${backendPort} --no-access-log`,
      url: `${backend}/health/ready`,
    },
    {
      command: `npm run start -- --hostname 127.0.0.1 --port ${frontendPort}`,
      url: frontend,
    },
  ],
});
