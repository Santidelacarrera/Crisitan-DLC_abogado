# Respaldo cifrado (base de datos y documentos) con infra/backup/backup.sh, ejecutado dentro de un contenedor porque Windows
# no trae bash ni gpg. Lo programa instalar.ps1 a diario; conserva 30 dias.
# Uso: respaldo.ps1 [-Destino C:\ruta] | respaldo.ps1 -Verificar C:\ruta\db-<marca>.dump.gpg (restaura en una base temporal y compara).
# Para tener copia fuera del PC, usa como -Destino una carpeta sincronizada (Google Drive, OneDrive) o copia la carpeta a un disco.
param([string]$Destino = "$env:USERPROFILE\Documents\ORBIT respaldos", [string]$Verificar)
$ErrorActionPreference = "Stop"

$root = (Resolve-Path "$PSScriptRoot\..\..").Path
if ($Verificar) {
    $Destino = Split-Path (Resolve-Path $Verificar).Path -Parent
    $script = "infra/backup/verify-restore.sh /backups/$(Split-Path $Verificar -Leaf)"
}
else {
    $script = "infra/backup/backup.sh /backups"
}
New-Item -ItemType Directory -Force $Destino | Out-Null
$log = Join-Path $Destino "respaldo.log"

$compose = "infra/prod/docker-compose.prod.yml:infra/office/docker-compose.office.yml"
# En PowerShell 5.1 redirigir la salida de error de un programa con "Stop" corta el script en la primera linea de progreso,
# y *>> escribiria el log en UTF-16; se captura y se agrega como texto.
$ErrorActionPreference = "Continue"
$out = docker run --rm `
    -v //var/run/docker.sock:/var/run/docker.sock -v "${root}:/w:ro" -v "${Destino}:/backups" -w /w `
    --env-file "$PSScriptRoot\respaldo.env" `
    -e COMPOSE_PROJECT_NAME=orbit -e COMPOSE_FILE=$compose -e COMPOSE_ENV_FILES=infra/office/.env.office `
    -e FILES_SERVICE=api -e FILES_DIR=/data/storage -e KEEP_DAYS=30 `
    docker:cli sh -c "apk add -q bash gnupg coreutils diffutils && bash $script" 2>&1
$code = $LASTEXITCODE
$out | ForEach-Object { "$_" } | Add-Content $log
Add-Content $log "$(Get-Date -Format s) termino con codigo $code"
exit $code
