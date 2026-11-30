#!/usr/bin/env bash
# Despliega una rama (por defecto origin/main) en el servidor por SSH: sube el codigo con git archive (el servidor no
# necesita acceso al repositorio), construye, respalda, migra y reinicia. Los secretos (.env.prod) quedan en el servidor.
# Uso, desde la raiz del repositorio: infra/prod/deploy.sh deploy@IP [ref]
set -euo pipefail

target="${1:?Indica usuario@servidor}"
ref="${2:-origin/main}"
git fetch -q origin
commit="$(git rev-parse --short "$ref")"

# .env.prod no esta en git, asi que no se toca; alertmanager.yml se excluye porque en el servidor lleva el correo real.
git archive --format=tar "$ref" | ssh "$target"   "tar -xf - -C /opt/orbit --exclude=infra/monitoring/alertmanager.yml && echo $commit > /opt/orbit/DEPLOYED_COMMIT"

ssh "$target" bash -s <<'EOF'
set -euo pipefail
cd /opt/orbit
dc() { docker compose -f infra/prod/docker-compose.prod.yml -p orbit --env-file infra/prod/.env.prod "$@"; }
dc build
# Un respaldo antes de migrar permite volver atras si una migracion falla.
if dc ps --status running db | grep -q db && [ -s /etc/orbit/backup.env ]; then
  sudo systemctl start orbit-backup.service
fi
dc up -d db redis
dc run --rm --no-deps api alembic upgrade head
dc up -d --remove-orphans
dc run --rm --no-deps api python -m app.preflight
echo "Desplegado $(cat DEPLOYED_COMMIT)"
EOF
