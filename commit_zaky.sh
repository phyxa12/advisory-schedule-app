#!/usr/bin/env bash
set -euo pipefail

EMAIL="$(git config user.email || true)"
if [ -z "$EMAIL" ]; then
  echo '[ERROR] git user.email belum diset!'
  echo 'Jalankan dulu: git config --global user.email "email-github-zaky@domain.com"'
  exit 1
fi
NAME="$(git config user.name || true)"
echo "Commit sebagai: $NAME <$EMAIL>"

if [ ! -f "backend/app.py" ]; then
  echo "[ERROR] Jalankan skrip ini dari root folder advisory-schedule-app!"
  exit 1
fi

if command -v python3 >/dev/null 2>&1 && python3 -c "import flask" >/dev/null 2>&1; then
  echo "=== Menjalankan unit & concurrency race tests ==="
  python3 -m unittest discover -s backend/tests -v
else
  echo "[INFO] Flask belum terpasang di Python lokal - lewati test lokal (akan diuji otomatis oleh Jenkins CI)."
fi

git checkout -B feat/backend-api-sqlite-wal
git add backend/app.py backend/Dockerfile backend/requirements.txt
git commit -m "feat(backend): implement flask sqlite wal advisory api with anti-double-booking"
git add backend/tests/test_app.py
git commit -m "test(backend): add unit and 10-thread concurrent race booking tests"
git push -u origin feat/backend-api-sqlite-wal

echo ""
echo "[SELESAI] Buka link ini untuk Create Pull Request -> Merge ke main:"
echo "https://github.com/phyxa12/advisory-schedule-app/compare/main...feat/backend-api-sqlite-wal?expand=1"
