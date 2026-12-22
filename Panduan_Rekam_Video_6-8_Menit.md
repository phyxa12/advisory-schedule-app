# Panduan Rekam Video Demo 6–8 Menit (Tinggal Ikuti Urutan)

**Target durasi:** `06:30 – 07:45` (masuk aman rentang wajib `6–8 menit`).  
**Rekomendasi layar:** Split screen — kiri Browser (`http://localhost:8080/` + tab Jenkins `http://localhost:8081/`), kanan PowerShell di folder `D:\Tugas KUliah\CC-TUBES\advisory-schedule-app`.

## Persiapan Sebelum Tekan Record (Sekali Saja)
1. Pastikan Docker Desktop & Jenkins (`jenkins\start_jenkins.ps1`) sudah menyala, dan `ngrok http 8081` aktif + webhook sudah terdaftar.
2. Jalankan reset bersih + preflight:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\demo_reset.ps1
   powershell -ExecutionPolicy Bypass -File .\scripts\demo_preflight.ps1
   ```
3. Siapkan perubahan CI/CD agar tinggal `git push`:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\demo_4_cicd_change.ps1 -NewVersion "1.1.0"
   ```
   *(Jangan di-push dulu! Push dilakukan langsung di Adegan 5.)*

---

## Alur Rekaman (5 Skenario Wajib Rubrik)

### 00:00 – 00:45 | Opening & Perkenalan Tim
- Tunjukkan `README.md` di GitHub / VS Code (nama & NIM: Faiz `101012330071`, Zaky `101012300005`, Khaza `101012300292`, plus tab **Contributors** GitHub).
- **Skrip santai:** *"Halo semuanya, kami dari kelompok Cloud Computing. Di video ini kami mendemokan tugas besar UAS Topik 7 yang dimodifikasi: Penjadwalan Bimbingan Tugas Akhir berbasis Slot Dosen dan anti-double-booking, berjalan di atas Docker Compose, Nginx Round Robin, SQLite WAL pada Named Volume, Grafana k6, dan Jenkins CI/CD."*

### 00:45 – 02:15 | Skenario 1: Demo Fitur CRUD & Workflow UI
- Di browser `http://localhost:8080/`:
  1. Di **Portal Mahasiswa**, ajukan bimbingan baru pada salah satu slot `Available` → tunjukkan slot otomatis berubah jadi `Booked`.
  2. Pindah ke **Portal Dosen Pembimbing**, coba tambah slot di jam yang bentrok → tunjukkan **HTTP 409 Conflict** tertolak otomatis.
  3. Klik **Beri Feedback** pada pengajuan baru tadi → ubah ke `Revision Requested` (dengan catatan revisi) → buka lagi dan ubah ke `Approved` → tunjukkan **Riwayat Feedback** tersimpan di modal `<dialog>`.
  4. Kembali ke **Portal Mahasiswa**, tunjukkan tombol **Batalkan** (atau batalkan satu pengajuan uji) → slot kembali `Available`.

### 02:15 – 03:20 | Skenario 2: Distribusi Nginx Round Robin & `X-Handled-By`
- Di browser, klik tombol **Uji Round Robin (6x)** di kanan atas → tunjukkan chip Container ID bergantian.
- Di PowerShell, jalankan:
  ```powershell
  powershell -ExecutionPolicy Bypass -File .\scripts\demo_1_loadbalancer.ps1 -Replicas 3 -Requests 9
  ```
- **Skrip santai:** *"Di sini Nginx 1.27.5 pakai dynamic DNS resolver dan algoritma Round Robin, jadi setelah kita scale backend ke 3 replika, header `X-Handled-By` langsung menampilkan ketiga Container ID secara bergiliran tanpa bentrok port."*

### 03:20 – 05:00 | Skenario 3: Live Stress Test `grafana/k6` (1 vs 3 Replika) & Race Test
- Di PowerShell, jalankan:
  ```powershell
  powershell -ExecutionPolicy Bypass -File .\scripts\demo_2_k6.ps1
  ```
- Sorot output layar:
  - Perbandingan **RPS**, **Avg Latency**, **p(95) < 300ms**, dan **error rate < 1%** antara 1 replika vs 3 replika.
  - Uji **race booking 10 VU paralel ke 1 slot**: tunjukkan hasil tepat **`1× HTTP 201 Created`** dan **`9× HTTP 409 Conflict`**.
- **Tips durasi:** Kalau video sudah agak panjang, kamu bisa percepat sedikit di editor saat fase 60 detik k6 berjalan (tetap tampilkan awal dan ringkasan akhirnya).

### 05:00 – 06:00 | Skenario 4: Uji Data Immunity (`docker rm -f`)
- Di PowerShell, jalankan:
  ```powershell
  powershell -ExecutionPolicy Bypass -File .\scripts\demo_3_immunity.ps1
  ```
- Refresh browser `http://localhost:8080/` dan tunjukkan pengajuan **`SENTINEL-...`** tetap ada padahal seluruh kontainer backend sudah dihapus paksa dengan `docker rm -f`!
- **Skrip santai:** *"Karena database SQLite WAL disimpan di Docker Named Volume `advisory-schedule-data`, saat seluruh kontainer backend kita hapus paksa dan dibangun ulang, data sentinel tetap 100% utuh."*

### 06:00 – 07:30 | Skenario 5: Simulasi CI/CD (`git push` → Jenkins Auto-Deploy)
- Buka tab Jenkins (`http://localhost:8081/job/advisory-schedule-pipeline/`) berdampingan dengan PowerShell.
- Jalankan:
  ```powershell
  git push origin main
  ```
- Tunjukkan:
  1. Webhook GitHub langsung memicu build baru di Jenkins (tanpa klik *Build Now*).
  2. Keempat stage hijau: **Checkout SCM → Syntax & Integrity Test → Build & Scale Deploy (`--scale backend=2`) → Health Check Verification**.
  3. Refresh browser `http://localhost:8080/` → badge **Versi App** berubah dari **`v1.0.0`** menjadi **`v1.1.0`**!
- **Penutup:** *"Seluruh komponen wajib — CRUD & workflow 2 entitas, Nginx Round Robin, stress test k6, Data Immunity, serta Jenkins CI/CD otomatis — sudah berjalan lancar. Sekian dari kelompok kami, terima kasih!"*
