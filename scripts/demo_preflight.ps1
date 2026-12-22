# Preflight check sebelum mulai merekam video demo 6-8 menit
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

Write-Host "=== [PREFLIGHT] Status Docker & Compose ===" -ForegroundColor Cyan
docker info --format "Docker Server {{.ServerVersion}} | CPUs={{.NCPU}} | RAM={{.MemTotal}}"
docker compose config -q
Write-Host "[OK] docker-compose.yml valid" -ForegroundColor Green

Write-Host "`n=== [PREFLIGHT] Kontainer Aktif ===" -ForegroundColor Cyan
docker compose ps

Write-Host "`n=== [PREFLIGHT] Health Check Endpoint & Frontend ===" -ForegroundColor Cyan
$uiCode = curl.exe -s -o NUL -w "%{http_code}" http://localhost:8080/
$apiCode = curl.exe -s -o NUL -w "%{http_code}" http://localhost:8080/api/health
Write-Host "Frontend http://localhost:8080/         -> HTTP $uiCode"
Write-Host "Backend  http://localhost:8080/api/health -> HTTP $apiCode"

Write-Host "`n=== [PREFLIGHT] Named Volume & Custom Bridge Network ===" -ForegroundColor Cyan
docker volume inspect advisory-schedule-data --format "Volume: {{.Name}} (Driver: {{.Driver}})"
docker network inspect app-net --format "Network: {{.Name}} (Driver: {{.Driver}})"

Write-Host "`nSIAP REKAM! Buka browser di http://localhost:8080/" -ForegroundColor Green
