# Instala o actualiza ORBIT LEGAL en un PC con Windows 11, Docker Desktop y Tailscale. Se puede volver a correr:
# conserva los secretos y los datos, reconstruye, migra y reinicia. Uso: doble clic en instalar.cmd.
# -Dominio es para probar en otro equipo (por ejemplo -Dominio localhost): no toca Tailscale, el respaldo programado ni la energia.
param([string]$Dominio)
$ErrorActionPreference = "Stop"
$real = -not $Dominio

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

# Pide una clave (sin mostrarla) y la prueba contra el proveedor; Enter vacio la omite.
function Read-ApiKey([string]$name, [string]$baseUrl, [string]$where) {
    Write-Host "Clave de $name (se crea en $where). Pegala y presiona Enter; Enter vacio para omitir."
    while ($true) {
        $key = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR(
            (Read-Host "Clave de $name" -AsSecureString))).Trim()
        if (-not $key) { return $null }
        try {
            Invoke-RestMethod -Uri "$baseUrl/models" -Headers @{ Authorization = "Bearer $key" } | Out-Null
            return $key
        }
        catch { Write-Host "$name rechazo la clave ($($_.Exception.Message)). Revisala y vuelve a pegarla." }
    }
}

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

if ($real) {
    # Los documentos van cifrados por la app, pero la base de datos (clientes, causas, notas) queda en el disco de Docker en
    # claro: si se roba el PC, solo el cifrado del disco la protege. La propiedad se lee sin permisos de administrador.
    # 1 = cifrado y activo, 3 = cifrando; cualquier otro valor (2 apagado, 5 suspendido, vacio sin soporte) no protege.
    $protection = (New-Object -ComObject Shell.Application).NameSpace("$env:SystemDrive\").Self.ExtendedProperty("System.Volume.BitLockerProtection")
    if (@(1, 3) -notcontains $protection) {
        Write-Host ""
        Write-Host "ATENCION: el disco $env:SystemDrive no esta cifrado (BitLocker o Cifrado de dispositivo)." -ForegroundColor Yellow
        Write-Host "Sin cifrado, quien se lleve el PC o su disco puede leer la base de datos de clientes y causas."
        Write-Host "Activalo en Configuracion > Privacidad y seguridad > Cifrado de dispositivo (o BitLocker en Windows Pro) y"
        Write-Host "guarda la clave de recuperacion fuera del PC."
        if ((Read-Host "Continuar sin cifrado de disco? (s/n)") -notmatch "^[sS]") { throw "Instalacion detenida: activa el cifrado del disco y vuelve a ejecutar." }
    }
}

if (-not (Test-Path $envFile)) {
    Write-Host "== Generando secretos (solo la primera vez)"
    $fileKey = [Convert]::ToBase64String((New-Secret 32)).Replace("+", "-").Replace("/", "_")
    Write-NoBom $envFile (@(
        "POSTGRES_PASSWORD=$(Get-Hex 24)",
        "ORBIT_APP_PASSWORD=$(Get-Hex 24)",
        "SECRET_KEY=$(Get-Hex 32)",
        "FILE_KEY=$fileKey",
        "METRICS_TOKEN=$(Get-Hex 24)"
    ) -join "`n")
    Protect-File $envFile
}
# Si el PC cambia de nombre en Tailscale, la app debe conocer su nueva direccion.
$lines = @(Get-Content $envFile | Where-Object { $_ -notmatch "^DOMAIN=" }) + "DOMAIN=$Dominio"
# Se agregan los ajustes que falten (tambien en instalaciones anteriores) sin cambiar los que ya estan.
# Un solo proceso de API basta para pocos usuarios, y cada proceso carga su copia del modelo de embeddings (~1 GB de RAM).
$defaults = [ordered]@{ API_WORKERS = "1"; NOTIFY_EMAIL = "false"; EMBEDDINGS_ENABLED = "true"; EMBEDDINGS_CACHE_DIR = "/data/models" }
foreach ($k in $defaults.Keys) { if (-not ($lines -match "^$k=")) { $lines += "$k=$($defaults[$k])" } }

if ($real -and -not ($lines -match "^LLM_ENABLED=")) {
    Write-Host ""
    Write-Host "== IA externa (opcional, se pregunta una sola vez)"
    Write-Host "Hace que el asistente razone: entiende cualquier pregunta, lee las causas y documentos completos, compara y"
    Write-Host "analiza; y que la lectura de documentos detecte mas datos (siempre quedan como sugeridos)."
    Write-Host "Principal: Gemini (con creditos; Google no usa estos datos para entrenar). Respaldo: Groq (gratis, limite diario)."
    Write-Host "Si ambos fallan, el asistente sigue funcionando sin IA externa."
    Write-Host "El texto de las preguntas, causas y documentos consultados se envia al proveedor. RUT, correos y celulares se"
    Write-Host "ocultan antes de enviarlos; los nombres de personas no."
    if ((Read-Host "Activar la IA externa? (s/n)") -match "^[sS]") {
        $gemini = Read-ApiKey "Gemini" "https://generativelanguage.googleapis.com/v1beta/openai" "https://aistudio.google.com/apikey"
        $groq = Read-ApiKey "Groq" "https://api.groq.com/openai/v1" "https://console.groq.com/keys"
    }
    $providers = @()
    # Gemini primero: mejor razonamiento y, al pagar con creditos, sus datos no se usan para entrenar.
    if ($gemini) { $providers += , @("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-4-hydrogen", $gemini) }
    if ($groq) { $providers += , @("https://api.groq.com/openai/v1", "openai/gpt-oss-120b", $groq) }
    if ($providers.Count -gt 0) {
        $lines += "LLM_ENABLED=true", "LLM_PROVIDER=openai_compatible", "LLM_REASONING_EFFORT=high", "LLM_EXTRACTION_ENABLED=true",
            "LLM_BASE_URL=$($providers[0][0])", "LLM_MODEL=$($providers[0][1])", "LLM_API_KEY=$($providers[0][2])"
        if ($providers.Count -gt 1) {
            $lines += "LLM_FALLBACK_BASE_URL=$($providers[1][0])", "LLM_FALLBACK_MODEL=$($providers[1][1])", "LLM_FALLBACK_API_KEY=$($providers[1][2])"
        }
        # El limite por minuto de Groq gratis no admite documentos largos; Gemini si.
        if ($gemini) { $lines += "LLM_EXTRACTION_MAX_CHARS=12000", "LLM_EXTRACTION_MAX_WINDOWS=4", "LLM_MAX_OUTPUT_TOKENS=16000" }
    }
    else { $lines += "LLM_ENABLED=false" }
}
Write-NoBom $envFile ($lines -join "`n")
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

if ($real) {
    Write-Host "== Publicando la app dentro de Tailscale (HTTPS)"
    # La primera vez Tailscale puede pedir activar HTTPS en su panel: abre el enlace que muestre y vuelve a ejecutar.
    Invoke-Checked "tailscale serve" { & $tailscale serve --bg http://127.0.0.1:8080 }
    if ($cfg.WHATSAPP_ENABLED -eq "true") {
        # Meta solo entrega mensajes a una URL publica. Funnel publica en internet SOLO la ruta del webhook (que exige la firma
        # de Meta); el resto de la app sigue visible solo dentro de Tailscale.
        Write-Host "== Publicando solo el webhook de WhatsApp (Tailscale Funnel)"
        Invoke-Checked "tailscale funnel" { & $tailscale funnel --bg --set-path /api/v1/whatsapp/webhook http://127.0.0.1:8080/api/v1/whatsapp/webhook }
        Write-Host "URL del webhook para Meta: https://$Dominio/api/v1/whatsapp/webhook"
    }

    Write-Host "== Programando el respaldo diario (13:00)"
    # Copia fuera del PC (decision del titular, 2026-12-07): Google Drive para escritorio, en modo transmision (unidad G:,
    # u otra letra) o en modo duplicado (carpeta del usuario). En ingles la carpeta se llama "My Drive".
    $roots = @(Get-PSDrive -PSProvider FileSystem | ForEach-Object { $_.Root }) + "$env:USERPROFILE\"
    $drive = $roots | ForEach-Object { Join-Path $_ "Mi unidad"; Join-Path $_ "My Drive" } | Where-Object { Test-Path $_ } | Select-Object -First 1
    $taskArgs = "-NoProfile -ExecutionPolicy Bypass -File `"$PSScriptRoot\respaldo.ps1`""
    if ($drive) {
        $copy = Join-Path $drive "ORBIT respaldos"
        $taskArgs += " -Copia `"$copy`""
        Write-Host "Copia fuera del PC: $copy (Google Drive)"
    }
    else {
        Write-Host "ATENCION: no encontre Google Drive para escritorio. Los respaldos quedaran solo en este PC." -ForegroundColor Yellow
        Write-Host "Instalalo desde https://www.google.com/drive/download/, inicia sesion y vuelve a ejecutar instalar.cmd."
    }
    $action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $taskArgs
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
