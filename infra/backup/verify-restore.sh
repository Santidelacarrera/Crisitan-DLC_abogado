#!/usr/bin/env bash
# Comprueba que un respaldo se puede restaurar: lo restaura en una base temporal y compara el numero de filas
# de cada tabla con el conteo tomado al respaldar (counts-<marca>.txt, misma instantanea que el volcado).
# Un respaldo anterior sin ese archivo se compara con la base en vivo, que pudo cambiar desde entonces. No toca la base de produccion.
# Uso: BACKUP_PASSPHRASE=... infra/backup/verify-restore.sh backups/db-<marca>.dump.gpg
set -euo pipefail

: "${BACKUP_PASSPHRASE:?Define BACKUP_PASSPHRASE}"
dump="${1:?Indica el archivo db-*.dump.gpg}"
source_db="${SOURCE_DB:-orbit}"
check_db="orbit_restore_check"
psql_db() { docker compose exec -T db psql -U orbit -v ON_ERROR_STOP=1 -At "$@"; }
cleanup() { psql_db -d postgres -c "DROP DATABASE IF EXISTS $check_db" >/dev/null 2>&1 || true; }
trap cleanup EXIT

stamp="$(basename "$dump" | sed 's/^db-//; s/\..*//')"
expected="$(dirname "$dump")/counts-$stamp.txt"
( cd "$(dirname "$dump")" && sha256sum --check --ignore-missing "manifest-$stamp.sha256" )

psql_db -d postgres -c "DROP DATABASE IF EXISTS $check_db" -c "CREATE DATABASE $check_db"
gpg --batch --quiet --decrypt --pinentry-mode loopback --passphrase "$BACKUP_PASSPHRASE" "$dump" \
  | docker compose exec -T db pg_restore -U orbit -d "$check_db" --no-owner --exit-on-error

counts() { psql_db -d "$1" < "$(dirname "$0")/row_counts.sql"; }

if [ -f "$expected" ]; then
  diff "$expected" <(counts "$check_db")
  echo "Restauracion verificada: las filas por tabla coinciden con las del momento del respaldo"
else
  echo "Sin $expected (respaldo anterior al conteo): se compara con la base en vivo $source_db" >&2
  diff <(counts "$source_db") <(counts "$check_db")
  echo "Restauracion verificada: las filas por tabla coinciden con $source_db"
fi
