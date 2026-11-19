import path from "node:path";
import { defineConfig } from "@playwright/test";

const backend = path.resolve(__dirname, "..", "backend");
const python = path.join(backend, process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python");
const API_PORT = 8300;
const WEB_PORT = 3300;

// Usa el Chrome instalado en el equipo (channel "chrome"): no descarga ningun navegador.
export default defineConfig({
  testDir: "./e2e",
  testMatch: "**/*.spec.ts",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  workers: 1,
  fullyParallel: false,
  reporter: [["list"]],
  use: { baseURL: `http://127.0.0.1:${WEB_PORT}`, channel: "chrome", trace: "retain-on-failure", screenshot: "only-on-failure" },
  webServer: [
    {
      command: `"${python}" -m uvicorn app.main:app --port ${API_PORT} --log-level warning`,
      cwd: backend,
      url: `http://127.0.0.1:${API_PORT}/api/health`,
      reuseExistingServer: false,
      stdout: "ignore",
      stderr: "ignore",
      env: {
        DATABASE_URL: "postgresql+psycopg://orbit_app:orbit_app_dev@localhost:5433/orbit_e2e",
        SECRET_KEY: "e2e-secret-key-with-more-than-32-bytes-in-it!!",
        FILE_KEY: "MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE=",
        COOKIE_SECURE: "false",
        STORAGE_DIR: path.join(backend, "storage_e2e"),
        LLM_ENABLED: "false", LLM_PROVIDER: "anthropic", LLM_API_KEY: "", LLM_BASE_URL: "", LLM_MODEL: "",
        SMTP_HOST: "", REDIS_URL: "", CLAMAV_HOST: "", METRICS_TOKEN: "",
      },
    },
    {
      command: `npx next build && npx next start -p ${WEB_PORT}`,
      timeout: 300_000,
      url: `http://127.0.0.1:${WEB_PORT}/login`,
      reuseExistingServer: false,
      stdout: "ignore",
      stderr: "ignore",
      env: { BACKEND_URL: `http://127.0.0.1:${API_PORT}` },
    },
  ],
});
