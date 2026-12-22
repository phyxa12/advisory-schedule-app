# DEMO 3: Uji Data Immunity (Named Volume `advisory-schedule-data` tahan `docker rm -f`)
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

Write-Host "=== 1. Siapkan Slot & Data Sentinel Baru ===" -ForegroundColor Cyan
$slotPayload = @{
    advisor_id = 2
    slot_date  = "2027-01-20"
    start_time = "13:00"
    end_time   = "13:45"
    mode       = "Offline"
    location   = "Gedung Deli T-204 (Uji Immunity)"
} | ConvertTo-Json -Compress

try {
    $slotRes = Invoke-RestMethod -Uri "http://localhost:8080/api/slots" -Method Post -ContentType "application/json" -Body $slotPayload
    $slotId = [int]$slotRes.slot.id
} catch {
    $slots = (Invoke-RestMethod -Uri "http://localhost:8080/api/slots" -Method Get).slots
    $existingSlot = $slots | Where-Object { $_.slot_date -eq "2027-01-20" -and $_.start_time -eq "13:00" } | Select-Object -First 1
    if (-not $existingSlot) { throw "Gagal membuat atau menemukan slot uji immunity." }
    $slotId = [int]$existingSlot.id
}

$sentinelTag = "SENTINEL-$(Get-Date -Format 'HHmmss')"
$apptPayload = @{
    slot_id       = $slotId
    student_name  = "Uji Data Immunity"
    student_nim   = "101012330071"
    thesis_title  = "$sentinelTag - Bukti Persistensi Named Volume"
    chapter       = "Bab 4"
    draft_url     = "https://docs.google.com/document/d/immunity-proof"
    student_notes = "Harus tetap ada setelah docker rm -f"
} | ConvertTo-Json -Compress

try {
    $created = Invoke-RestMethod -Uri "http://localhost:8080/api/appointments" -Method Post -ContentType "application/json" -Body $apptPayload
    $sentinelId = [int]$created.appointment.id
    $sentinelTitle = $created.appointment.thesis_title
    $oldContainer = $created.served_by_container_id
    Write-Host "[OK] Sentinel dibuat: ID=$sentinelId | Kontainer lama=$oldContainer" -ForegroundColor Green
    Write-Host "     Judul: $sentinelTitle" -ForegroundColor Green
} catch {
    $appts0 = (Invoke-RestMethod -Uri "http://localhost:8080/api/appointments" -Method Get).appointments
    $existingAppt = $appts0 | Where-Object { [int]$_.slot_id -eq $slotId } | Select-Object -First 1
    if (-not $existingAppt) { throw "Gagal membuat atau menemukan appointment sentinel." }
    $sentinelId = [int]$existingAppt.id
    $sentinelTitle = $existingAppt.thesis_title
    Write-Host "[INFO] Memakai sentinel existing pada slot #${slotId}: ID=$sentinelId" -ForegroundColor Yellow
    Write-Host "       Judul: $sentinelTitle" -ForegroundColor Yellow
}

if ($sentinelId -le 0) { throw "FATAL: sentinelId tidak valid ($sentinelId)." }

Write-Host "`n=== 2. HAPUS PAKSA SEMUA KONTAINER BACKEND (docker rm -f) ===" -ForegroundColor Red
$backendIds = docker compose ps -q backend
Write-Host "Menghapus kontainer: $($backendIds -join ', ')"
docker rm -f $backendIds
docker compose ps

Write-Host "`n=== 3. Bangun Ulang Backend (2 Replika) & Tunggu Nginx Resolve ===" -ForegroundColor Cyan
docker compose up -d --scale backend=2
Start-Sleep -Seconds 6
docker compose ps

Write-Host "`n=== 4. Verifikasi Data Sentinel MASIH UTUH ===" -ForegroundColor Cyan
$check = Invoke-RestMethod -Uri "http://localhost:8080/api/appointments/$sentinelId" -Method Get
if ([int]$check.appointment.id -eq $sentinelId -and $check.appointment.thesis_title -eq $sentinelTitle) {
    Write-Host "[PASS] DATA IMMUNITY TERBUKTI 100%!" -ForegroundColor Green
    Write-Host "       ID=$($check.appointment.id) | Judul=$($check.appointment.thesis_title)" -ForegroundColor Green
    Write-Host "       Dilayani oleh kontainer BARU: $($check.served_by_container_id)" -ForegroundColor Green
} else {
    throw "GAGAL: Data sentinel hilang atau berubah setelah docker rm -f!"
}
