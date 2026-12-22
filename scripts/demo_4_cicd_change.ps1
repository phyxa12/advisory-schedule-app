# DEMO 4: Ubah versi badge UI untuk memicu Jenkins CI/CD via git push
param(
    [string]$NewVersion = "1.1.0"
)
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

Write-Host "=== Update APP_VERSION ke $NewVersion di docker-compose.yml & .env.example ===" -ForegroundColor Cyan
$compose = Get-Content "$ProjectRoot\docker-compose.yml" -Raw
$compose = $compose -replace 'APP_VERSION: "\$\{APP_VERSION:-[^"]+\}"', "APP_VERSION: `"`${APP_VERSION:-$NewVersion}`""
Set-Content -Path "$ProjectRoot\docker-compose.yml" -Value $compose -NoNewline

$envEx = Get-Content "$ProjectRoot\.env.example" -Raw
$envEx = $envEx -replace 'APP_VERSION=.*', "APP_VERSION=$NewVersion"
Set-Content -Path "$ProjectRoot\.env.example" -Value $envEx -NoNewline

git add docker-compose.yml .env.example
git commit -m "chore(demo): bump APP_VERSION to $NewVersion for Jenkins CI/CD webhook demo"
Write-Host "`nSIAP PUSH! Jalankan perintah ini saat merekam adegan CI/CD:" -ForegroundColor Green
Write-Host "  git push origin main" -ForegroundColor Yellow
