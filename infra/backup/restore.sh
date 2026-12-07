#!/usr/bin/env bash
# Restaura un respaldo de backup.sh sobre la base y los archivos en uso: es para recuperar el sistema (PC nuevo, disco danado),
# no para revisar un respaldo (eso es verify-restore.sh, que no toca nada).
# Uso: BACKUP_PASSPHRASE=... [FILES_SERVICE=api FILES_DIR=/data/storage] [FORCE=1] infra/backup/restore.sh backups/db-<marca>.dump.gpg
# Reemplaza todo lo que haya en la base orbit. Sin FORCE=1 se niega si la base ya tiene datos de un estudio, para que un
# error de carpeta no borre el trabajo del dia. Los documentos solo se abren con el FILE_KEY con que se respaldaron.
set -euo pipefail

: "${BACKUP_PASSPHRASE:?Define BACKUP_PASSPHRASE}"
dump="${1:?Indica el archivo db-*.dump.gpg}"
stamp="$(basename "$dump" | sed 's/^db-//; s/\..*//')"
dir="$(dirname "$dump")"
files_archive="$dir/files-$stamp.tar.gz.gpg"
files_dir="${FILES_DIR:-/data/storage}"
files_service="${FILES_SERVICE:-api}"
psql_db() { docker compose exec -T db psql -U orbit -v ON_ERROR_STOP=1 -qAt "$@"; }
decrypt() { gpg --batch --quiet --decrypt --pinentry-mode loopback --passphrase "$BACKUP_PASSPHRASE" "$1"; }

( cd "$dir" && sha256sum --check --quiet "manifest-$stamp.sha256" )
[ -f "$files_archive" ] || { echo "Falta $files_archive: sin el, los documentos no se recuperan" >&2; exit 1; }

existing="$(psql_db -d orbit -c "SELECT CASE WHEN to_regclass('public.organizations') IS NULL THEN 0 ELSE (SELECT count(*) FROM organizations) END")"
if [ "$existing" != "0" ] && [ "${FORCE:-}" != "1" ]; then
  echo "La base ya tiene $existing estudio(s). Para reemplazarla de todos modos: FORCE=1" >&2
  exit 1
fi

# La API y el worker se detienen para que nadie escriba durante la restauracion.
docker compose stop api worker
psql_db -d postgres -c "DROP DATABASE IF EXISTS orbit WITH (FORCE)" -c "CREATE DATABASE orbit OWNER orbit"
decrypt "$dump" | docker compose exec -T db pg_restore -U orbit -d orbit --exit-on-error

decrypt "$files_archive" | docker compose run --rm --no-deps -T --entrypoint sh "$files_service" -c \
  "find '$files_dir' -mindepth 1 -delete && tar xzf - -C '$(dirname "$files_dir")'"

# Se compara antes de arrancar: el worker podria purgar memoria vencida y mover los conteos.
diff "$dir/counts-$stamp.txt" <(psql_db -d orbit < "$(dirname "$0")/row_counts.sql")
docker compose up -d api worker
echo "Restaurado el respaldo $stamp: las filas por tabla coinciden con las del momento del respaldo"
