# Instala o actualiza ORBIT LEGAL en un PC con Windows 11, Docker Desktop y Tailscale. Se puede volver a correr:
# conserva los secretos y los datos, reconstruye, migra y reinicia. Uso: doble clic en instalar.cmd.
# -Dominio es para probar en otro equipo (por ejemplo -Dominio localhost): no toca Tailscale, el respaldo programado ni la energia.
param([string]$Dominio)
$ErrorActionPreference = "Stop"

$root = (Resolve-Path "$PSScriptRoot\..\..").Path
$envFile = "$PSScriptRoot\.env.office"
$backupEnv = "$PSScriptRoot\respaldo.env"
$tailscale = "$env:ProgramFiles\Tailscale\tailscale.exe"
Set-Location $root

function Invoke-Checked([string]$what, [scriptblock]$cmd) {
    & $cmd
    if ($LASTEXITCODE -ne 0) { throw "Fallo: $what (codigo $LASTEXITCODE)" }
}
function Invoke-Compose { $input | docker compose -p orbit -f infra/prod/docker-compose.prod.yml -f infra/office/docker-compose.office.yml --env-file $envFile @args }
function New-Secret([int]$bytes) {
    $b = New-Object byte[] $bytes
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
    return $b
}
function Get-Hex([int]$bytes) { return -join ((New-Secret $bytes) | ForEach-Object { $_.ToString("x2") }) }
# Los .env se escriben sin BOM: Docker Compose leeria el BOM como parte del primer nombre de variable.
function Write-NoBom([string]$path, [string]$text) { [IO.File]::WriteAllText($path, $text, (New-Object Text.UTF8Encoding $false)) }
# Solo el usuario actual puede leer los archivos con secretos.
function Protect-File([string]$path) { icacls $path /inheritance:r /grant:r "$($env:USERNAME):(M)" | Out-Null }

Write-Host "== Revisando requisitos"
docker info --format "{{.ServerVersion}}" | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Docker Desktop no esta corriendo. Abrelo, espera a que diga 'Engine running' y vuelve a ejecutar." }

if (-not $Dominio) {
    if (-not (Test-Path $tailscale)) { throw "Falta Tailscale. Instalalo desde https://tailscale.com/download/windows e inicia sesion." }
    $status = & $tailscale status --json | ConvertFrom-Json
    if ($status.BackendState -ne "Running") { throw "Tailscale no tiene la sesion iniciada. Abre Tailscale, inicia sesion y vuelve a ejecutar." }
    $Dominio = $status.Self.DNSName.TrimEnd(".")
}
Write-Host "Direccion de la app: https://$Dominio"

if (-not (Test-Path $envFile)) {
    Write-Host "== Generando secretos (solo la primera vez)"
    $fileKey = [Convert]::ToBase64String((New-Secret 32)).Replace("+", "-").Replace("/", "_")
    Write-NoBom $envFile (@(
        "DOMAIN=$Dominio",
        "POSTGRES_PASSWORD=$(Get-Hex 24)",
        "ORBIT_APP_PASSWORD=$(Get-Hex 24)",
        "SECRET_KEY=$(Get-Hex 32)",
        "FILE_KEY=$fileKey",
        "METRICS_TOKEN=$(Get-Hex 24)",
        "API_WORKERS=2",
        "NOTIFY_EMAIL=false"
    ) -join "`n")
    Protect-File $envFile
}
else {
    # Si el PC cambia de nombre en Tailscale, la app debe conocer su nueva direccion.
    $current = Get-Content $envFile
    Write-NoBom $envFile ((($current | Where-Object { $_ -notmatch "^DOMAIN=" }) + "DOMAIN=$Dominio") -join "`n")
}
if (-not (Test-Path $backupEnv)) {
    Write-NoBom $backupEnv "BACKUP_PASSPHRASE=$(Get-Hex 32)"
    Protect-File $backupEnv
}
$cfg = @{}
Get-Content $envFile | ForEach-Object { $k, $v = $_ -split "=", 2; $cfg[$k] = $v }

Write-Host "== Construyendo (la primera vez tarda 10-20 minutos)"
Invoke-Checked "build" { Invoke-Compose build }
Invoke-Checked "base de datos" { Invoke-Compose up -d --wait db redis }

# El rol de la API no es superusuario ni salta RLS; la migracion 0008 le da sus permisos, por eso va antes de migrar.
$sql = @"
DO `$`$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'orbit_app') THEN
    CREATE ROLE orbit_app LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
  END IF;
END `$`$;
ALTER ROLE orbit_app PASSWORD '$($cfg.ORBIT_APP_PASSWORD)';
"@
Invoke-Checked "rol orbit_app" { $sql | Invoke-Compose exec -T db psql -U orbit -d orbit -v ON_ERROR_STOP=1 -q }
Invoke-Checked "migraciones" { Invoke-Compose run --rm --no-deps api alembic upgrade head }
Invoke-Checked "arranque" { Invoke-Compose up -d --remove-orphans }
Invoke-Checked "verificacion previa" { Invoke-Compose run --rm --no-deps api python -m app.preflight }

$real = -not $PSBoundParameters.ContainsKey("Dominio")
if ($real) {
    Write-Host "== Publicando la app dentro de Tailscale (HTTPS)"
    # La primera vez Tailscale puede pedir activar HTTPS en su panel: abre el enlace que muestre y vuelve a ejecutar.
    Invoke-Checked "tailscale serve" { & $tailscale serve --bg http://127.0.0.1:8080 }

    Write-Host "== Programando el respaldo diario (13:00)"
    $action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$PSScriptRoot\respaldo.ps1`""
    $trigger = New-ScheduledTaskTrigger -Daily -At "13:00"
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 2)
    Register-ScheduledTask -TaskName "ORBIT LEGAL respaldo" -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null

    # Si el PC se suspende, la app deja de responder desde fuera.
    powercfg /change standby-timeout-ac 0
    powercfg /change hibernate-timeout-ac 0
}

$orgs = "SELECT count(*) FROM organizations;" | Invoke-Compose exec -T db psql -U orbit -d orbit -qAt
if ([int]$orgs -eq 0) {
    Write-Host "== Primer usuario (el abogado). Al entrar, la app pedira configurar la verificacion en dos pasos."
    $body = @{
        organization_name = Read-Host "Nombre del estudio"
        full_name = Read-Host "Nombre completo"
        email = Read-Host "Correo"
        password = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR(
            (Read-Host "Contrasena (12 caracteres o mas)" -AsSecureString)))
    } | ConvertTo-Json
    Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8080/api/v1/auth/bootstrap" -ContentType "application/json; charset=utf-8" `
        -Body ([Text.Encoding]::UTF8.GetBytes($body)) | Out-Null
    Write-Host "Usuario creado."
}

Write-Host ""
Write-Host "Listo. Entra desde cualquier dispositivo con Tailscale a: https://$Dominio"
Write-Host "Guarda una copia de infra\office\.env.office y infra\office\respaldo.env fuera de este PC (por ejemplo en un pendrive"
Write-Host "guardado en un lugar seguro): sin FILE_KEY y BACKUP_PASSPHRASE los documentos y respaldos no se pueden abrir."
