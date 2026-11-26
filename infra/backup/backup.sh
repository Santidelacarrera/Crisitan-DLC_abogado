#!/usr/bin/env bash
# Respaldo cifrado de la base de datos y de los archivos subidos.
# Uso: BACKUP_PASSPHRASE=... [KEEP_DAYS=30] infra/backup/backup.sh [directorio_destino]
# En produccion los archivos estan en un volumen Docker: FILES_SERVICE=api FILES_DIR=/data/storage los toma desde ese contenedor,
# y COMPOSE_FILE=infra/prod/docker-compose.prod.yml apunta a la base de produccion (sin el, se usa la de desarrollo).
# Con KEEP_DAYS se borran los respaldos con mas de esos dias, pero solo despues de crear y verificar el nuevo.
# Requiere docker compose (servicio db), gpg y tar. Los archivos de documentos ya estan cifrados con FILE_KEY:
# sin esa clave los respaldos de archivos no sirven; guardala por separado del respaldo.
set -euo pipefail

: "${BACKUP_PASSPHRASE:?Define BACKUP_PASSPHRASE (no se guarda en ningun archivo)}"
dest="${1:-backups}"
files_dir="${FILES_DIR:-backend/storage}"
files_service="${FILES_SERVICE:-}"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$dest"

encrypt() {
  gpg --batch --yes --quiet --symmetric --cipher-algo AES256 \
      --pinentry-mode loopback --passphrase "$BACKUP_PASSPHRASE" --output "$1"
}

docker compose exec -T db pg_dump -U orbit -Fc orbit | encrypt "$dest/db-$stamp.dump.gpg"

if [ -n "$files_service" ]; then
  docker compose exec -T "$files_service" tar czf - -C "$(dirname "$files_dir")" "$(basename "$files_dir")"     | encrypt "$dest/files-$stamp.tar.gz.gpg"
elif [ -d "$files_dir" ]; then
  tar czf - -C "$(dirname "$files_dir")" "$(basename "$files_dir")" | encrypt "$dest/files-$stamp.tar.gz.gpg"
elif [ -n "${FILES_DIR:-}" ]; then
  # Una ruta indicada que no existe es un error de configuracion: saltarla dejaria los documentos sin respaldo.
  echo "FILES_DIR=$files_dir no existe; revisa FILES_DIR o usa FILES_SERVICE" >&2; exit 1
fi

(cd "$dest" && sha256sum ./*-"$stamp".*.gpg > "manifest-$stamp.sha256")
# El respaldo nuevo debe existir y ser legible antes de borrar nada.
for f in "$dest"/*-"$stamp".*.gpg; do
  [ -s "$f" ] || { echo "El respaldo $f esta vacio; no se purga nada" >&2; exit 1; }
done
(cd "$dest" && sha256sum --check --quiet "manifest-$stamp.sha256")

if [ -n "${KEEP_DAYS:-}" ]; then
  find "$dest" -maxdepth 1 \( -name 'db-*.dump.gpg' -o -name 'files-*.tar.gz.gpg' -o -name 'manifest-*.sha256' \) \
       -mtime "+$KEEP_DAYS" -print -delete | sed 's/^/Purgado: /'
fi
echo "Respaldo escrito en $dest (marca $stamp)"
