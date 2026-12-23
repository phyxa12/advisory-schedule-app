# Sistem Penjadwalan Bimbingan Tugas Akhir (Cloud-Native Advisory Hub)

Tugas Besar UAS — **Cloud Computing & Containerization** (Telkom University, Dosen Pengampu: CSO) — **Grup H**.  
**Topik Studi Kasus:** Modifikasi **Topik 7 (Opsi A)** — *Penjadwalan Bimbingan Tugas Akhir Berbasis Slot Dosen dengan Validasi Anti-Double-Booking & Riwayat Feedback*.

- **Repositori GitHub:** https://github.com/phyxa12/advisory-schedule-app
- **Video Demo & Uji Keandalan (07:47):** https://drive.google.com/file/d/19kNd9rSgsijzw8aMVJSELgRYeu7VwMJZ/view?usp=drivesdk

---

## 1. Anggota Kelompok & Pembagian Peran

| Nama | NIM | Peran Utama | Area Kontribusi |
|---|---|---|---|
| **Faiz Aditia Zain** | `101012330071` | Docker Compose, Nginx LB, Grafana k6 & Integrasi | `docker-compose.yml`, `nginx/`, `tests/`, `scripts/demo_*.ps1` |
| **Zaky Habiburrohman** | `101012300005` | Backend Python REST API, SQLite WAL & Testing | `backend/app.py`, `backend/Dockerfile`, `backend/tests/test_app.py` |
| **Khaza Ilmifikra Rif'a Kadar** | `101012300292` | Frontend UI (Vanilla JS) & Jenkins CI/CD | `frontend/`, `Jenkinsfile`, `jenkins/` |

---

## 2. Arsitektur Multi-Container

Seluruh layanan berjalan terisolasi di dalam **Custom Bridge Network (`app-net`)** dan data disimpan permanen di **Docker Named Volume (`advisory-schedule-data`)**.

```mermaid
flowchart LR
    U["Browser / User"] -->|"HTTP :8080"| N["Nginx 1.27.5 LB + Static UI<br/>(upstream Round Robin + resolve)"]
    K["grafana/k6 Container"] -->|"http://nginx:80"| N
    N -->|"app-net (:5000)"| B1["backend-1 (Flask/Gunicorn)"]
    N -->|"app-net (:5000)"| B2["backend-2 (Flask/Gunicorn)"]
    N -->|"app-net (:5000)"| BN["backend-N (scale-out)"]
    B1 --> V[("Named Volume:<br/>advisory-schedule-data<br/>(/data/advisory.db - SQLite WAL)")]
    B2 --> V
    BN --> V
    J["Jenkins CI/CD (localhost:8081)"] -->|"Webhook Push &<br/>docker compose --scale backend=2"| N
```

### Poin Desain Kunci
- **Dynamic Round Robin (OSS Nginx `1.27.5-alpine`):** Menggunakan `resolver 127.0.0.11 valid=5s ipv6=off;`, `zone backend_zone 64k;`, dan `server backend:5000 resolve;` sehingga Nginx otomatis menemukan replika baru saat `docker compose up -d --scale backend=N` maupun setelah `docker rm -f`.
- **Zero Host Bind-Mount di Nginx:** `nginx/nginx.conf` dan `frontend/` dibakar langsung ke image Nginx sehingga aman di-build dari dalam kontainer Jenkins.
- **Pelacakan Kontainer:** Setiap respons API menyertakan header HTTP **`X-Handled-By: <container_id>`**, header **`X-Upstream-Addr`**, serta field JSON `served_by_container_id`.
- **Relasi 2 Entitas & Anti-Double-Booking:**
  - `advisors` → `advisor_slots` (`Available` ↔ `Booked`, proteksi tumpang tindih jam `409 Conflict`).
  - `advisor_slots` (1-to-1) ↔ `appointments` (`UNIQUE(slot_id)` + `BEGIN IMMEDIATE` + atomic conditional `UPDATE` menjamin hanya 1 pemenang `201` dan lainnya `409`).
  - `appointments` → `feedback_logs` (workflow `Pending → Approved / Revision Requested → Completed`, dengan `Completed` bersifat terminal).
- **Safe Multi-Replica SQLite WAL:** Inisialisasi skema & seeding dijaga `fcntl.flock(LOCK_EX)` pada `/data/.init.lock` di dalam named volume bersama, ditambah `busy_timeout=1500` dan retry otomatis (`503` bila jenuh).

---

## 3. Daftar Endpoint REST API

Akses publik melalui Nginx menggunakan prefix **`/api/`** (contoh: `http://localhost:8080/api/appointments`), serta `/health` langsung tersedia di root.

| Method | Endpoint | Fungsi | Kode Status |
|---|---|---|---|
| `GET` | `/health` / `/api/health` | Status kesehatan layanan & Container ID | `200`, `503` |
| `GET` | `/api/stats` | Ringkasan statistik slot & status bimbingan | `200` |
| `GET` | `/api/advisors` | Daftar dosen pembimbing & jumlah slot tersedia | `200` |
| `GET` | `/api/slots` | Daftar slot (`?status=Available|Booked`, `?advisor_id=`) | `200`, `400` |
| `POST` | `/api/slots` | Tambah slot dosen (validasi bentrok jam) | `201`, `400`, `404`, `409` |
| `DELETE` | `/api/slots/{id}` | Hapus slot (ditolak bila sedang `Booked`) | `200`, `404`, `409` |
| `GET` | `/api/appointments` | Daftar pengajuan (`?status=`, `?advisor_id=`, `?q=`) | `200`, `400` |
| `GET` | `/api/appointments/{id}` | Detail pengajuan beserta `feedback_logs` | `200`, `404` |
| `POST` | `/api/appointments` | Ajukan bimbingan & klaim slot secara atomik | `201`, `400`, `404`, `409` |
| `PUT` | `/api/appointments/{id}/feedback` | Ubah status & simpan feedback/revisi dosen | `200`, `400`, `404`, `409` |
| `DELETE` | `/api/appointments/{id}` | Batalkan pengajuan (bukan `Completed`) & rilis slot | `200`, `404`, `409` |

---

## 4. Instalasi & Menjalankan Secara Lokal

```powershell
# 1. Jalankan stack dengan 2 replika backend
docker compose up -d --build --scale backend=2

# 2. Cek status & jaringan/volume
docker compose ps
docker network inspect app-net
docker volume inspect advisory-schedule-data

# 3. Buka Frontend UI
# http://localhost:8080/

# 4. Uji distribusi Round Robin (gunakan curl.exe di PowerShell 5.1)
powershell -ExecutionPolicy Bypass -File .\scripts\demo_1_loadbalancer.ps1 -Replicas 3 -Requests 9

# 5. Jalankan unit test & concurrency race test (lokal Python)
python -m unittest discover -s backend/tests -v
```

---

## 5. Horizontal Scaling & Benchmark Grafana k6

Skrip berada di:
- `tests/stress_test.js` — *Read-heavy API benchmark* (ramp 10 → 25 → 60 VUs, `sleep(0.15)`) dengan threshold `http_req_failed < 1%`, `p(95) < 300ms`, `checks > 99%`.
- `tests/race_booking_test.js` — Uji balapan 10 VU paralel memesan 1 slot yang sama (target tepat `1× 201 Created` dan `9× 409 Conflict`).

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\demo_2_k6.ps1
```

### Tabel Hasil Benchmark Aktual (`grafana/k6`, `PEAK_VUS=60`, `sleep(0.15)`)

| Skenario | Replika | Total Req | Throughput (RPS) | Avg Latency | Median | p(90) | p(95) Latency | Max | Error Rate | Checks | Threshold |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Baseline | `1` | `16.682` | `256,57` | `2,02 ms` | `1,71 ms` | `3,08 ms` | `3,99 ms` | `30,28 ms` | `0,00%` | `100,00%` | PASS |
| Scale-Out | `3` | `16.684` | `256,18` | `1,84 ms` | `1,70 ms` | `2,56 ms` | `2,91 ms` | `12,96 ms` | `0,00%` | `100,00%` | PASS |

**Analisis Singkat Hasil Nyata:**
- Karena *workload* utama bersifat *read-heavy* pada SQLite mode `WAL` (~1,7–2,0 ms per request) dan setiap VU menyisipkan jeda `sleep(0.15)` (model *closed-VU*), *throughput* rata-rata kedua skenario dibatasi oleh laju kedatangan VU (~`256 req/s`).
- Penskalakan dari **1 → 3 replika** memberikan peningkatan nyata pada **konsistensi latensi ekor**: **`p(95)` turun 27,1%** (`3,99 ms` → `2,91 ms`), **latensi rata-rata turun 8,9%** (`2,02 ms` → `1,84 ms`), dan **lonjakan maksimum (`max`) turun 57,2%** (`30,28 ms` → `12,96 ms`) dengan **`0,00%` error** serta **`100,00%` checks** lulus.
- **Uji Konkurensi Anti-Double-Booking (`tests/race_booking_test.js`, 10 VU paralel → 1 slot):** tepat **`1× HTTP 201 Created`**, **`9× HTTP 409 Conflict`**, dan **`0,00%` HTTP error**.

---

## 6. Uji Data Immunity (`docker rm -f`)

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\demo_3_immunity.ps1
```
Skrip membuat pengajuan sentinel baru, menghapus paksa seluruh kontainer backend (`docker rm -f`), membangun ulang 2 replika backend, lalu membuktikan data sentinel tetap utuh dilayani oleh Container ID yang baru.

---

## 7. Otomatisasi CI/CD Jenkins & GitHub Webhook

`Jenkinsfile` deklaratif mengeksekusi **4 stage**:
1. **Checkout SCM** — menarik commit terbaru dari GitHub via PAT.
2. **Syntax & Integrity Test** — `python3 -m py_compile`, `unittest` (termasuk race test), dan `docker compose config -q`.
3. **Build & Scale Deploy** — `docker compose up -d --build --scale backend=2`.
4. **Health Check Verification** — memvalidasi UI (`http://host.docker.internal:8080/`) serta memverifikasi **seluruh** ID kontainer backend aktif muncul pada header `X-Handled-By`.

Menjalankan Jenkins lokal (`http://localhost:8081`):
```powershell
powershell -ExecutionPolicy Bypass -File .\jenkins\start_jenkins.ps1
ngrok http 8081
```
Integrasikan repository GitHub dengan Jenkins menggunakan *Fine-Grained Personal Access Token* (`Contents: Read-only`, ID credential `github-pat-readonly`), aktifkan **GitHub hook trigger for GITScm polling** beserta **Poll SCM** (`H/5 * * * *`), lalu arahkan *GitHub Webhook* (*Payload URL*: `https://<domain-ngrok>/github-webhook/`, *Content type*: `application/json`, *Just the push event*).
