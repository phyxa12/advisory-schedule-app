# Reset bersih environment & Named Volume sebelum mulai merekam video
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

Write-Host "=== Reset stack & volume advisory-schedule-data ke data awal bersih ===" -ForegroundColor Yellow
docker compose down -v
docker compose up -d --build --scale backend=2
Start-Sleep -Seconds 6
docker compose ps
$code = curl.exe -s -o NUL -w "%{http_code}" http://localhost:8080/api/health
Write-Host "`nReset selesai! Health HTTP $code — Aplikasi siap di http://localhost:8080/" -ForegroundColor Green
