#!/usr/bin/env bash
# Prueba de carga con servidor y generador dentro de contenedores Linux (evita el retardo de ACK de TCP en Windows).
# Uso: infra/loadtest/run.sh [workers] [concurrencia] [segundos]
# SCALE=1 siembra ademas un volumen grande (infra/loadtest/scale.sql).
# Requiere docker compose con el servicio db levantado e imagen orbit-test (docker build --build-arg INSTALL_EXTRAS="[dev]" -t orbit-test backend).
set -euo pipefail

workers="${1:-1}"
concurrency="${2:-20}"
duration="${3:-20}"
only="${4:-}"   # opcional: solo las acciones con este texto, por ejemplo POST
network="$(basename "$(pwd)")_default"
db_url="postgresql+psycopg://orbit_app:orbit_app_dev@db:5432/orbit_load"
admin_url="postgresql+psycopg://orbit:orbit_dev@db:5432/orbit_load"
env_args=(-e "DATABASE_URL=$db_url" -e "MIGRATION_DATABASE_URL=$admin_url" -e COOKIE_SECURE=false
          -e SECRET_KEY=load-test-secret-key-with-more-than-32-bytes!! -e FILE_KEY=MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE=)

docker rm -f orbit-api-load >/dev/null 2>&1 || true
docker compose exec -T db psql -U orbit -d postgres -q -c "DROP DATABASE IF EXISTS orbit_load WITH (FORCE)" -c "CREATE DATABASE orbit_load"
docker run --rm --network "$network" "${env_args[@]}" orbit-test alembic upgrade head >/dev/null 2>&1

docker run -d --name orbit-api-load --network "$network" "${env_args[@]}" orbit-test \
  uvicorn app.main:app --host 0.0.0.0 --port 8200 --workers "$workers" --log-level warning >/dev/null
trap 'docker rm -f orbit-api-load >/dev/null 2>&1 || true' EXIT
for _ in $(seq 1 30); do
  docker run --rm --network "$network" orbit-test python -c "import httpx;httpx.get('http://orbit-api-load:8200/api/health').raise_for_status()" >/dev/null 2>&1 && break
  sleep 1
done

if [ -n "${SCALE:-}" ]; then
  docker run --rm --network "$network" orbit-test python scripts/loadtest.py --base-url http://orbit-api-load:8200     --email abogado@carga.cl --password 'Carga-Prueba-Local-2026' --bootstrap --seed 1 --concurrency 1 --duration 1 >/dev/null
  docker compose exec -T db psql -U orbit -d orbit_load -q -f - < infra/loadtest/scale.sql
fi

echo "workers=$workers"
docker run --rm --network "$network" orbit-test python scripts/loadtest.py --base-url http://orbit-api-load:8200 \
  --email abogado@carga.cl --password 'Carga-Prueba-Local-2026' --bootstrap --seed 300 \
  --concurrency "$concurrency" --duration "$duration" ${only:+--only "$only"}
