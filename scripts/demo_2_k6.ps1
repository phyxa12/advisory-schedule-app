# DEMO 2: Stress Test Grafana k6 (1 Replika vs 3 Replika) + Race Test Anti-Double-Booking
param(
    [int]$PeakVUs = 60,
    [switch]$SkipRace
)
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot
New-Item -ItemType Directory -Force -Path "$ProjectRoot\tests\results" | Out-Null

function Run-K6Scenario([int]$Replicas, [string]$OutFile) {
    Write-Host "`n============================================================" -ForegroundColor Cyan
    Write-Host "   K6 BENCHMARK: $Replicas REPLIKA (PEAK_VUS=$PeakVUs)" -ForegroundColor Cyan
    Write-Host "============================================================" -ForegroundColor Cyan
    docker compose up -d --scale backend=$Replicas
    Start-Sleep -Seconds 7
    docker compose ps backend
    docker run --rm --network app-net `
        -e BASE_URL=http://nginx:80 `
        -e PEAK_VUS=$PeakVUs `
        -v "${ProjectRoot}\tests:/tests" `
        grafana/k6 run --summary-export="/tests/results/$OutFile" /tests/stress_test.js
}

Run-K6Scenario -Replicas 1 -OutFile "k6_1replica.json"
Start-Sleep -Seconds 5
Run-K6Scenario -Replicas 3 -OutFile "k6_3replicas.json"

if (-not $SkipRace) {
    Write-Host "`n============================================================" -ForegroundColor Magenta
    Write-Host "   K6 RACE TEST: 10 BOOKING PARALEL KE 1 SLOT (1x201, 9x409)" -ForegroundColor Magenta
    Write-Host "============================================================" -ForegroundColor Magenta
    docker run --rm --network app-net `
        -e BASE_URL=http://nginx:80 `
        -v "${ProjectRoot}\tests:/tests" `
        grafana/k6 run /tests/race_booking_test.js
}

Write-Host "`n=== Perbandingan Singkat (JSON tersimpan di tests/results/) ===" -ForegroundColor Green
python -c "
import json, pathlib
for label, fn in [('1 Replika', 'k6_1replica.json'), ('3 Replika', 'k6_3replicas.json')]:
    p = pathlib.Path(r'tests/results') / fn
    if not p.exists(): continue
    d = json.loads(p.read_text(encoding='utf-8'))['metrics']
    rps = d['http_reqs']['rate']
    avg = d['http_req_duration']['avg']
    p95 = d['http_req_duration']['p(95)']
    err = d['http_req_failed']['value'] * 100
    chk = d['checks']['value'] * 100
    print(f'{label:10s} | RPS={rps:7.2f} | Avg={avg:6.2f}ms | P95={p95:6.2f}ms | Err={err:.2f}% | Checks={chk:.2f}%')
"
