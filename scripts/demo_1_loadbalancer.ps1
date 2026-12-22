# DEMO 1: Bukti Nginx Round Robin & Header X-Handled-By across replicas
param(
    [int]$Replicas = 3,
    [int]$Requests = 9
)
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

Write-Host "=== Scale backend ke $Replicas replika ===" -ForegroundColor Cyan
docker compose up -d --scale backend=$Replicas
Write-Host "Menunggu 6 detik agar Nginx dynamic DNS resolve selesai..." -ForegroundColor Gray
Start-Sleep -Seconds 6

Write-Host "`n=== Status Kontainer Aktif ===" -ForegroundColor Cyan
docker compose ps

Write-Host "`n=== Kirim $Requests Request Berurutan ke http://localhost:8080/api/health ===" -ForegroundColor Cyan
$seen = @{}
for ($i = 1; $i -le $Requests; $i++) {
    $raw = curl.exe -s -i "http://localhost:8080/api/health?demo=$i"
    $handledBy = ($raw | Select-String -Pattern "^X-Handled-By:\s*(.+)$").Matches.Groups[1].Value.Trim()
    $upstream  = ($raw | Select-String -Pattern "^X-Upstream-Addr:\s*(.+)$").Matches.Groups[1].Value.Trim()
    $seen[$handledBy] = $true
    Write-Host ("Req {0}: X-Handled-By = {1} | X-Upstream-Addr = {2}" -f $i, $handledBy, $upstream) -ForegroundColor White
}

Write-Host ("`nRINGKASAN: {0} kontainer backend unik melayani {1} permintaan!" -f $seen.Count, $Requests) -ForegroundColor Green
