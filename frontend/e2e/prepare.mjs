// Prepara una base aislada (orbit_e2e) y un puerto propio para las pruebas E2E; nunca toca la base de desarrollo.
import { spawnSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const backend = path.join(root, "backend");
const python = path.join(backend, process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python");

const env = {
  ...process.env,
  DATABASE_URL: "postgresql+psycopg://orbit_app:orbit_app_dev@localhost:5433/orbit_e2e",
  MIGRATION_DATABASE_URL: "postgresql+psycopg://orbit:orbit_dev@localhost:5433/orbit_e2e",
  SECRET_KEY: "e2e-secret-key-with-more-than-32-bytes-in-it!!",
  FILE_KEY: "MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE=",
  COOKIE_SECURE: "false",
  STORAGE_DIR: path.join(backend, "storage_e2e"),
  LLM_ENABLED: "false", LLM_PROVIDER: "anthropic", LLM_API_KEY: "", LLM_BASE_URL: "", LLM_MODEL: "",
  SMTP_HOST: "", REDIS_URL: "", CLAMAV_HOST: "", METRICS_TOKEN: "",
};

function run(command, args, options = {}) {
  const result = spawnSync(command, args, { stdio: "inherit", env, cwd: root, ...options });
  if (result.status !== 0) {
    console.error(`Fallo: ${command} ${args.join(" ")}`);
    process.exit(result.status ?? 1);
  }
}

const reset = ["-q", "-c", "DROP DATABASE IF EXISTS orbit_e2e WITH (FORCE)", "-c", "CREATE DATABASE orbit_e2e"];
if (process.env.CI) {
  // En CI la base es un servicio del job: se usa psql directamente en vez de docker compose.
  run("psql", [process.env.E2E_ADMIN_URL ?? "postgresql://orbit:orbit_dev@localhost:5433/postgres", ...reset]);
} else {
  run("docker", ["compose", "exec", "-T", "db", "psql", "-U", "orbit", "-d", "postgres", ...reset]);
}
run(python, ["-m", "alembic", "upgrade", "head"], { cwd: backend, stdio: ["ignore", "ignore", "inherit"] });
console.log("Base orbit_e2e lista.");
