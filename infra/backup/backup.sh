#!/usr/bin/env bash
# Respaldo cifrado de la base de datos y de los archivos subidos.
# Uso: BACKUP_PASSPHRASE=... infra/backup/backup.sh [directorio_destino]
# Requiere docker compose (servicio db), gpg y tar. Los archivos de documentos ya estan cifrados con FILE_KEY:
# sin esa clave los respaldos de archivos no sirven; guardala por separado del respaldo.
set -euo pipefail

: "${BACKUP_PASSPHRASE:?Define BACKUP_PASSPHRASE (no se guarda en ningun archivo)}"
dest="${1:-backups}"
files_dir="${FILES_DIR:-backend/storage}"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$dest"

encrypt() {
  gpg --batch --yes --quiet --symmetric --cipher-algo AES256 \
      --pinentry-mode loopback --passphrase "$BACKUP_PASSPHRASE" --output "$1"
}

docker compose exec -T db pg_dump -U orbit -Fc orbit | encrypt "$dest/db-$stamp.dump.gpg"

if [ -d "$files_dir" ]; then
  tar czf - -C "$(dirname "$files_dir")" "$(basename "$files_dir")" | encrypt "$dest/files-$stamp.tar.gz.gpg"
fi

(cd "$dest" && sha256sum ./*-"$stamp".*.gpg > "manifest-$stamp.sha256")
echo "Respaldo escrito en $dest (marca $stamp)"
