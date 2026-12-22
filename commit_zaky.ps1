$ErrorActionPreference = "Stop"

$email = (git config user.email).Trim()
if (-not $email) {
    Write-Host "[ERROR] git user.email belum diset!" -ForegroundColor Red
    Write-Host 'Jalankan dulu: git config --global user.email "email-github-zaky@domain.com"' -ForegroundColor Yellow
    exit 1
}
$name = (git config user.name).Trim()
Write-Host "Commit sebagai: $name <$email>" -ForegroundColor Cyan

if (-not (Test-Path "backend/app.py")) {
    Write-Host "[ERROR] Jalankan skrip ini dari root folder advisory-schedule-app!" -ForegroundColor Red
    exit 1
}

# Jalankan unit test jika Python + Flask tersedia (tidak memblokir bila Flask belum terpasang)
if (Get-Command python -ErrorAction SilentlyContinue) {
    python -c "import flask" 2>$null
    if ($LASTEXITCODE -eq 0) {
        Write-Host "=== Menjalankan unit & concurrency race tests ===" -ForegroundColor Cyan
        python -m unittest discover -s backend/tests -v
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    } else {
        Write-Host "[INFO] Flask belum terpasang di Python lokal - lewati test lokal (akan diuji otomatis oleh Jenkins CI)." -ForegroundColor Yellow
    }
}

git checkout -B feat/backend-api-sqlite-wal
git add backend/app.py backend/Dockerfile backend/requirements.txt
git commit -m "feat(backend): implement flask sqlite wal advisory api with anti-double-booking"
git add backend/tests/test_app.py
git commit -m "test(backend): add unit and 10-thread concurrent race booking tests"
git push -u origin feat/backend-api-sqlite-wal

Write-Host "`n[SELESAI] Sekarang buka GitHub dan klik Create Pull Request -> Merge ke main:" -ForegroundColor Green
Write-Host "https://github.com/phyxa12/advisory-schedule-app/compare/main...feat/backend-api-sqlite-wal?expand=1" -ForegroundColor Yellow
