# Panduan Jejak Kolaborasi Git & Integrasi GitHub → Jenkins

Panduan ini memastikan syarat rubrik **"Setiap anggota tim wajib memiliki riwayat commit yang relevan dan terverifikasi pada branch utama"** terpenuhi dengan rapi sebelum dikumpulkan.

## 1. Pembagian Peran Tim

| Anggota | NIM | Peran Utama | File Tanggung Jawab |
|---|---|---|---|
| **Faiz Aditia Zain** | `101012330071` | Docker Compose, Nginx LB, k6 & Integrasi | `docker-compose.yml`, `nginx/`, `tests/`, `scripts/demo_*.ps1` |
| **Zaky Habiburrohman** | `101012300005` | Backend Python REST API & SQLite WAL | `backend/app.py`, `backend/Dockerfile`, `backend/tests/test_app.py` |
| **Khaza Ilmifikra Rif'a Kadar** | `101012300292` | Frontend UI & Jenkins CI/CD Pipeline | `frontend/`, `Jenkinsfile`, `jenkins/` |

## 2. Mengapa Commit Bisa "Tidak Terverifikasi" di GitHub?

GitHub mengaitkan commit ke akun masing-masing mahasiswa berdasarkan **email di `git config user.email`**:
- Kalau commit dibuat pakai email yang **belum terdaftar** di akun GitHub anggota tersebut, namanya hanya muncul abu-abu tanpa foto profil / tidak masuk grafik *Contributors*.
- **Solusi wajib:** Setiap anggota menjalankan perintah ini di laptop masing-masing **sebelum** membuat commit:
  ```bash
  git config --global user.name "Nama Lengkap GitHub"
  git config --global user.email "email-yang-terdaftar-di-github@domain.com"
  ```
  *(Bisa juga pakai email `noreply` dari GitHub Settings → Emails.)*

## 3. Langkah Cepat Kolaborasi (Sekitar 5–10 Menit)

### A. Faiz (Owner Repo) — Buat Repo & Invite Anggota
1. Repository publik kelompok sudah tersedia di **`https://github.com/phyxa12/advisory-schedule-app`**.
2. Commit fondasi Faiz (Docker Compose, Nginx `1.27.5-alpine`, skrip Grafana k6, skrip demo, & dokumentasi) sudah di-push ke branch `main`.
3. Buka **GitHub Repo → Settings → Collaborators → Add people**:
   - Invite **Zaky Habiburrohman** (`101012300005`)
   - Invite **Khaza Ilmifikra Rif'a Kadar** (`101012300292`)
   - Pastikan keduanya menekan **Accept Invitation** lewat email/notifikasi GitHub.

### B. Zaky & Khaza — Buat Branch, Commit Relevan, dan Merge Pull Request ke `main`
Supaya setiap anggota benar-benar punya commit asli yang terhubung ke akun GitHub masing-masing di `main`:

**Zaky (Backend & Test — gunakan `Paket_Commit_Zaky_101012300005.zip`):**
```bash
git clone https://github.com/phyxa12/advisory-schedule-app.git
cd advisory-schedule-app
# Ekstrak Paket_Commit_Zaky_101012300005.zip ke folder ini, lalu jalankan:
#   Windows PowerShell: .\commit_zaky.ps1
#   Git Bash / Linux  : bash commit_zaky.sh
```
→ Buka Pull Request di GitHub → **Merge pull request** ke `main`.

**Khaza (Frontend & Jenkins CI/CD — gunakan `Paket_Commit_Khaza_101012300292.zip`):**
```bash
git clone https://github.com/phyxa12/advisory-schedule-app.git
cd advisory-schedule-app
# Ekstrak Paket_Commit_Khaza_101012300292.zip ke folder ini, lalu jalankan:
#   Windows PowerShell: .\commit_khaza.ps1
#   Git Bash / Linux  : bash commit_khaza.sh
```
→ Buka Pull Request di GitHub → **Merge pull request** ke `main`.

*(Jika Faiz nantinya menyempurnakan `README.md` atau hasil k6 terbaru, otomatis ketiga anggota tampil lengkap di tab **Insights → Contributors** dan **Commits (`main`)**!)*

### C. Verifikasi Sebelum Kumpulkan
Buka `https://github.com/phyxa12/advisory-schedule-app/graphs/contributors` dan `commits/main` — pastikan **ketiga nama & avatar** (Faiz, Zaky, Khaza) muncul dengan commit yang relevan.

> **Tips Aman:** Jika laptop Zaky/Khaza sedang tidak sempat dipakai, **jangan** memalsukan identitas commit pakai akun orang lain jika tidak perlu — lebih baik mereka lakukan edit kecil yang nyata langsung lewat **GitHub Web Editor (`Edit this file` → Create Pull Request → Merge)** atau GitHub Codespaces dari HP/browser! Commit lewat web GitHub otomatis bertanda **Verified** ✅.

## 4. Setup GitHub PAT & Webhook untuk Jenkins CI/CD

1. **Buat Fine-Grained Personal Access Token (PAT):**
   - GitHub → *Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token*
   - Repository access: pilih repo `advisory-schedule-app`
   - Permissions: **Contents → Read-only**
2. **Jalankan Jenkins Lokal:**
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\jenkins\start_jenkins.ps1
   ```
   Buka `http://localhost:8081`, selesaikan wizard awal, lalu buat Credential:
   - *Manage Jenkins → Credentials → Global → Add Credentials* → Kind: **Username with password**, ID: `github-pat-readonly`, Username: `<username-github>`, Password: `<PAT>`.
3. **Buat Pipeline Job:**
   - *New Item* → nama: `advisory-schedule-pipeline` → tipe: **Pipeline**
   - Build Triggers: centang **GitHub hook trigger for GITScm polling** DAN centang **Poll SCM** (isi jadwal `H/5 * * * *` — wajib pada plugin GitHub modern agar endpoint `/poll` aktif).
   - Pipeline → Definition: **Pipeline script from SCM** → SCM: **Git** → Repository URL: HTTPS repo → Credentials: `github-pat-readonly` → Branch: `*/main` → Script Path: `Jenkinsfile`.
4. **Aktifkan Ngrok & Daftarkan Webhook di GitHub:**
   ```powershell
   ngrok http 8081
   ```
   - Salin URL HTTPS ngrok (contoh: `https://abc123.ngrok-free.app`).
   - GitHub Repo → *Settings → Webhooks → Add webhook*:
     - **Payload URL:** `https://abc123.ngrok-free.app/github-webhook/` *(wajib diakhiri `/`)*
     - **Content type:** `application/json`
     - **Events:** *Just the push event*
5. Klik **Build Now** sekali untuk memastikan pipeline hijau, lalu saat merekam video cukup jalankan `scripts\demo_4_cicd_change.ps1` diikuti `git push origin main`!
