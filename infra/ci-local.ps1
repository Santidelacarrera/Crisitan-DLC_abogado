# Replica local de .github/workflows/ci.yml, para cuando el CI de GitHub no esta disponible.
# Uso, desde la raiz del repo:  powershell -File infra/ci-local.ps1 [-SkipE2E] [-Container]
#   -Container  ademas corre OCR, antivirus y documentos dentro de la imagen del backend (Tesseract) con ClamAV real.
param([switch]$SkipE2E, [switch]$Container)
# Cada paso se juzga por su codigo de salida: con "Stop", PowerShell 5.1 aborta ante cualquier linea que docker escriba en stderr.
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root "backend\.venv\Scripts\python.exe"

function Invoke-Step([string]$name, [scriptblock]$body) {
    Write-Host "`n== $name" -ForegroundColor Cyan
    & $body
    if ($LASTEXITCODE -ne 0) { Write-Host "FALLO: $name" -ForegroundColor Red; exit $LASTEXITCODE }
}

Set-Location $root
Invoke-Step "base de datos y redis" { docker compose up -d --wait db redis }

Set-Location (Join-Path $root "backend")
$env:SECRET_KEY = "ci-secret-key-with-at-least-32-bytes!!"
$env:FILE_KEY = "MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE="
Invoke-Step "pip-audit" { & $python -m pip_audit --skip-editable }
Invoke-Step "pytest" { & $python -m pytest -q -p no:cacheprovider }

if ($Container) {
    Invoke-Step "imagen de pruebas" { docker build -q --build-arg "INSTALL_EXTRAS=[dev]" -t orbit-test . }
    docker rm -f ci-local-clamav 2>$null | Out-Null
    Invoke-Step "clamav" { docker run -d --rm --name ci-local-clamav -p 3310:3310 clamav/clamav:stable }
    # clamd tarda en cargar las firmas; sin esta espera las pruebas de antivirus se omiten en vez de fallar.
    $deadline = (Get-Date).AddMinutes(5)
    while ((Get-Date) -lt $deadline -and -not ((cmd /c "docker logs ci-local-clamav 2>&1") -match "clamd started")) { Start-Sleep 5 }
    $db = "host.docker.internal:5433/orbit_test"
    Invoke-Step "OCR, antivirus y documentos en contenedor" {
        docker run --rm --add-host=host.docker.internal:host-gateway `
            -e "TEST_ADMIN_DATABASE_URL=postgresql+psycopg://orbit:orbit_dev@$db" `
            -e "TEST_DATABASE_URL=postgresql+psycopg://orbit_app:orbit_app_dev@$db" `
            -e TEST_CLAMAV_HOST=host.docker.internal orbit-test `
            python -m pytest -q -p no:cacheprovider tests/test_documents.py tests/test_ocr_quality.py tests/test_antivirus.py tests/test_document_versions.py
    }
    docker rm -f ci-local-clamav | Out-Null
}

Set-Location (Join-Path $root "frontend")
Invoke-Step "npm ci" { npm ci --no-audit --no-fund }
Invoke-Step "npm audit" { npm audit --omit=dev --audit-level=high }
Invoke-Step "typecheck" { npm run typecheck }
Invoke-Step "vitest" { npm test }
Invoke-Step "build" { npm run build }
if (-not $SkipE2E) { Invoke-Step "e2e" { npm run e2e } }

Write-Host "`nCI local: todo paso." -ForegroundColor Green
