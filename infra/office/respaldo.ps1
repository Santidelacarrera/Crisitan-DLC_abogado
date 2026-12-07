# Respaldo cifrado (base de datos y documentos) con infra/backup/backup.sh, ejecutado dentro de un contenedor porque Windows
# no trae bash ni gpg. Lo programa instalar.ps1 a diario; conserva 30 dias.
# Uso: respaldo.ps1 [-Destino C:\ruta] [-Copia "G:\Mi unidad\ORBIT respaldos"] | respaldo.ps1 -Verificar C:\ruta\db-<marca>.dump.gpg
# (-Verificar restaura en una base temporal y compara) | respaldo.ps1 -Restaurar C:\ruta\db-<marca>.dump.gpg [-Forzar]
# (-Restaurar reemplaza la base y los documentos en uso; sin -Forzar se niega si la base ya tiene datos).
# -Copia replica los respaldos en una carpeta sincronizada (Google Drive para escritorio) para tener copia fuera del PC.
# El respaldo se crea primero en -Destino, en el disco local: Docker no puede montar la unidad virtual de Google Drive.
param([string]$Destino = "$env:USERPROFILE\Documents\ORBIT respaldos", [string]$Copia, [string]$Verificar, [string]$Restaurar,
      [switch]$Forzar)
$ErrorActionPreference = "Stop"

$root = (Resolve-Path "$PSScriptRoot\..\..").Path
$force = ""
if ($Restaurar) {
    $Destino = Split-Path (Resolve-Path $Restaurar).Path -Parent
    $script = "infra/backup/restore.sh /backups/$(Split-Path $Restaurar -Leaf)"
    if ($Forzar) { $force = "1" }
}
elseif ($Verificar) {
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
    -e FILES_SERVICE=api -e FILES_DIR=/data/storage -e KEEP_DAYS=30 -e FORCE=$force `
    docker:cli sh -c "apk add -q bash gnupg coreutils diffutils && bash $script" 2>&1
$code = $LASTEXITCODE
$out | ForEach-Object { "$_" } | Add-Content $log
Add-Content $log "$(Get-Date -Format s) termino con codigo $code"

if ($Copia -and -not $Verificar -and -not $Restaurar -and $code -eq 0) {
    # Replica exacta de los respaldos locales: lo que backup.sh purgo por antiguedad tambien sale de la copia.
    $patterns = "db-*.dump.gpg", "files-*.tar.gz.gpg", "manifest-*.sha256", "counts-*.txt"
    try {
        $ErrorActionPreference = "Stop"
        New-Item -ItemType Directory -Force $Copia | Out-Null
        $local = Get-ChildItem -File -Include $patterns -Path "$Destino\*"
        $names = $local | ForEach-Object Name
        $copied = 0
        foreach ($f in $local) {
            $target = Join-Path $Copia $f.Name
            if (-not (Test-Path $target) -or (Get-Item $target).Length -ne $f.Length) { Copy-Item $f.FullName $target -Force; $copied++ }
        }
        $removed = 0
        Get-ChildItem -File -Include $patterns -Path "$Copia\*" | Where-Object { $names -notcontains $_.Name } |
            ForEach-Object { Remove-Item $_.FullName; $removed++ }
        Add-Content $log "$(Get-Date -Format s) copia en $Copia`: $copied copiados, $removed purgados"
    }
    catch {
        Add-Content $log "$(Get-Date -Format s) fallo la copia en $Copia`: $($_.Exception.Message)"
        exit 3
    }
}
exit $code
