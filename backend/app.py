"""Thesis Advisory Scheduling API (Topik 7 Modifikasi Opsi A).

Features:
- Two-entity relation: advisors / advisor_slots <-> appointments (+ feedback_logs)
- Anti-double-booking via SQLite BEGIN IMMEDIATE + UNIQUE(slot_id) + atomic UPDATE
- Workflow transitions: Pending -> Approved | Revision Requested -> Completed
- Shared SQLite WAL storage on Docker Named Volume (advisory-schedule-data)
- Safe multi-replica initialization via fcntl.flock on /data/.init.lock
- Container ID tracking on X-Handled-By header and served_by_container_id JSON field
"""
from __future__ import annotations

import os
import re
import socket
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from flask import Flask, jsonify, request

try:
    import fcntl  # POSIX (Linux containers)
except ImportError:  # Windows host unit testing fallback
    fcntl = None  # type: ignore[assignment]

CONTAINER_ID = os.getenv("CONTAINER_ID") or socket.gethostname()
APP_VERSION = os.getenv("APP_VERSION", "1.0.0")
DB_PATH = Path(os.getenv("DB_PATH", "/data/advisory.db"))

VALID_CHAPTERS = {"Bab 1", "Bab 2", "Bab 3", "Bab 4", "Bab 5"}
VALID_MODES = {"Online", "Offline"}
VALID_FEEDBACK_STATUSES = {"Approved", "Revision Requested", "Completed"}
ALLOWED_TRANSITIONS = {
    "Pending": {"Approved", "Revision Requested"},
    "Revision Requested": {"Approved", "Revision Requested"},
    "Approved": {"Completed", "Revision Requested"},
    "Completed": set(),
}
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_RE = re.compile(r"^\d{2}:\d{2}$")
NIM_RE = re.compile(r"^\d{6,15}$")

_THREAD_INIT_LOCK = threading.Lock()
_BUSY_RETRIES = 3
_BUSY_BACKOFF_SEC = 0.08


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def is_valid_http_url(value: str) -> bool:
    try:
        parsed = urlparse(value)
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False


def is_valid_date(value: str) -> bool:
    if not DATE_RE.match(value):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def is_valid_time(value: str) -> bool:
    if not TIME_RE.match(value):
        return False
    try:
        datetime.strptime(value, "%H:%M")
        return True
    except ValueError:
        return False


def wrap_payload(data: dict[str, Any]) -> dict[str, Any]:
    out = dict(data)
    out.setdefault("served_by_container_id", CONTAINER_ID)
    out.setdefault("app_version", APP_VERSION)
    return out


def ok(data: dict[str, Any], status: int = 200):
    return jsonify(wrap_payload(data)), status


def err(message: str, status: int):
    return jsonify(wrap_payload({"error": message, "status_code": status})), status


def get_connection(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=2.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 1500;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    return conn


@contextmanager
def file_lock(lock_path: Path):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with _THREAD_INIT_LOCK:
        if fcntl is None:
            yield
            return
        with open(lock_path, "a+") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def init_db(db_path: Path | None = None) -> None:
    target = Path(db_path or DB_PATH)
    lock_path = target.parent / ".init.lock"
    with file_lock(lock_path):
        conn = get_connection(target)
        try:
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("BEGIN IMMEDIATE;")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    key   TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS advisors (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    name       TEXT NOT NULL UNIQUE,
                    nidn       TEXT NOT NULL UNIQUE,
                    expertise  TEXT NOT NULL,
                    room       TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS advisor_slots (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    advisor_id  INTEGER NOT NULL REFERENCES advisors(id) ON DELETE CASCADE,
                    slot_date   TEXT NOT NULL,
                    start_time  TEXT NOT NULL,
                    end_time    TEXT NOT NULL,
                    mode        TEXT NOT NULL CHECK (mode IN ('Online', 'Offline')),
                    location    TEXT NOT NULL,
                    status      TEXT NOT NULL DEFAULT 'Available' CHECK (status IN ('Available', 'Booked')),
                    created_at  TEXT NOT NULL,
                    UNIQUE (advisor_id, slot_date, start_time, end_time)
                );

                CREATE TABLE IF NOT EXISTS appointments (
                    id               INTEGER PRIMARY KEY AUTOINCREMENT,
                    slot_id          INTEGER NOT NULL UNIQUE REFERENCES advisor_slots(id),
                    advisor_id       INTEGER NOT NULL REFERENCES advisors(id),
                    student_name     TEXT NOT NULL,
                    student_nim      TEXT NOT NULL,
                    thesis_title     TEXT NOT NULL,
                    chapter          TEXT NOT NULL,
                    draft_url        TEXT NOT NULL,
                    student_notes    TEXT NOT NULL DEFAULT '',
                    status           TEXT NOT NULL DEFAULT 'Pending'
                                     CHECK (status IN ('Pending', 'Approved', 'Revision Requested', 'Completed')),
                    advisor_feedback TEXT NOT NULL DEFAULT '',
                    created_at       TEXT NOT NULL,
                    updated_at       TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS feedback_logs (
                    id             INTEGER PRIMARY KEY AUTOINCREMENT,
                    appointment_id INTEGER NOT NULL REFERENCES appointments(id) ON DELETE CASCADE,
                    prev_status    TEXT NOT NULL,
                    new_status     TEXT NOT NULL,
                    note           TEXT NOT NULL,
                    created_at     TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_slots_advisor_date
                    ON advisor_slots(advisor_id, slot_date);
                CREATE INDEX IF NOT EXISTS idx_appointments_status
                    ON appointments(status);
                CREATE INDEX IF NOT EXISTS idx_feedback_appt
                    ON feedback_logs(appointment_id);
                """
            )
            # Re-open explicit IMMEDIATE transaction because executescript commits implicitly
            conn.execute("BEGIN IMMEDIATE;")
            seeded = conn.execute("SELECT value FROM meta WHERE key = 'seeded'").fetchone()
            if not seeded:
                now = utc_now()
                advisors_seed = [
                    ("Dr. Cahyo Alhazim, S.T., M.T.", "0412088501", "Cloud Computing & Distributed Systems", "Gedung Panambulai T-301", now),
                    ("Ir. Rina Sari Dewi, M.Kom.", "0421058802", "Computer Networks & SDN", "Gedung Deli T-204", now),
                    ("Dr. Budi Santoso, M.T.", "0409118203", "Cybersecurity & DevSecOps", "Gedung Oepadi T-408", now),
                ]
                conn.executemany(
                    "INSERT OR IGNORE INTO advisors (name, nidn, expertise, room, created_at) VALUES (?, ?, ?, ?, ?)",
                    advisors_seed,
                )
                advisor_rows = {
                    r["nidn"]: r["id"]
                    for r in conn.execute("SELECT id, nidn FROM advisors").fetchall()
                }
                c_id = advisor_rows["0412088501"]
                r_id = advisor_rows["0421058802"]
                b_id = advisor_rows["0409118203"]

                slots_seed = [
                    (c_id, "2026-12-26", "09:00", "09:45", "Offline", "Gedung Panambulai T-301", "Booked", now),
                    (c_id, "2026-12-26", "10:00", "10:45", "Online", "https://meet.google.com/lab-cloud-01", "Available", now),
                    (c_id, "2026-12-28", "13:30", "14:15", "Offline", "Gedung Panambulai T-301", "Available", now),
                    (r_id, "2026-12-26", "11:00", "11:45", "Online", "https://meet.google.com/lab-net-02", "Booked", now),
                    (r_id, "2026-12-29", "09:30", "10:15", "Offline", "Gedung Deli T-204", "Available", now),
                    (b_id, "2026-12-27", "14:00", "14:45", "Online", "https://meet.google.com/lab-sec-03", "Available", now),
                    (b_id, "2026-12-29", "10:30", "11:15", "Offline", "Gedung Oepadi T-408", "Available", now),
                ]
                conn.executemany(
                    """INSERT OR IGNORE INTO advisor_slots
                       (advisor_id, slot_date, start_time, end_time, mode, location, status, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    slots_seed,
                )

                slot1 = conn.execute(
                    "SELECT id FROM advisor_slots WHERE advisor_id=? AND slot_date='2026-12-26' AND start_time='09:00'",
                    (c_id,),
                ).fetchone()
                slot4 = conn.execute(
                    "SELECT id FROM advisor_slots WHERE advisor_id=? AND slot_date='2026-12-26' AND start_time='11:00'",
                    (r_id,),
                ).fetchone()

                if slot1:
                    conn.execute(
                        """INSERT OR IGNORE INTO appointments
                           (slot_id, advisor_id, student_name, student_nim, thesis_title, chapter,
                            draft_url, student_notes, status, advisor_feedback, created_at, updated_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            slot1["id"], c_id,
                            "Raka Pratama", "101012300112",
                            "Optimasi Autoscaling Horizontal Kubernetes pada Trafik Burst Kampus",
                            "Bab 3",
                            "https://docs.google.com/document/d/demo-bab3-raka",
                            "Mohon review diagram arsitektur dan metrik k6.",
                            "Approved",
                            "Metodologi sudah tepat, lanjutkan pengambilan data 3 skenario beban.",
                            now, now,
                        ),
                    )
                    appt1 = conn.execute(
                        "SELECT id FROM appointments WHERE slot_id = ?", (slot1["id"],)
                    ).fetchone()
                    if appt1:
                        conn.execute(
                            """INSERT INTO feedback_logs (appointment_id, prev_status, new_status, note, created_at)
                               VALUES (?, ?, ?, ?, ?)""",
                            (appt1["id"], "Pending", "Approved", "Metodologi sudah tepat, lanjutkan pengambilan data 3 skenario beban.", now),
                        )

                if slot4:
                    conn.execute(
                        """INSERT OR IGNORE INTO appointments
                           (slot_id, advisor_id, student_name, student_nim, thesis_title, chapter,
                            draft_url, student_notes, status, advisor_feedback, created_at, updated_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            slot4["id"], r_id,
                            "Nadia Putri Lestari", "101012300205",
                            "Analisis Load Balancing Layer-7 Berbasis Envoy pada Layanan Microservice",
                            "Bab 2",
                            "https://docs.google.com/document/d/demo-bab2-nadia",
                            "Apakah perbandingan paper sudah cukup mutakhir?",
                            "Pending",
                            "",
                            now, now,
                        ),
                    )

                conn.execute("INSERT INTO meta (key, value) VALUES ('seeded', '1')")
            conn.execute("COMMIT;")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
        finally:
            conn.close()


def run_with_retry(fn: Callable[[sqlite3.Connection], Any], db_path: Path):
    last_exc: Exception | None = None
    for attempt in range(_BUSY_RETRIES):
        conn = get_connection(db_path)
        try:
            return fn(conn)
        except sqlite3.OperationalError as exc:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            msg = str(exc).lower()
            if "locked" in msg or "busy" in msg:
                last_exc = exc
                time.sleep(_BUSY_BACKOFF_SEC * (attempt + 1))
                continue
            raise
        finally:
            conn.close()
    raise RuntimeError(f"DATABASE_BUSY: {last_exc}")


def create_app(db_path: Path | None = None, auto_init: bool = True) -> Flask:
    app = Flask(__name__)
    target_db = Path(db_path or DB_PATH)
    app.config["DB_PATH"] = target_db

    if auto_init:
        init_db(target_db)

    @app.after_request
    def attach_headers(response):
        response.headers["X-Handled-By"] = CONTAINER_ID
        response.headers["X-App-Version"] = APP_VERSION
        return response

    @app.errorhandler(RuntimeError)
    def handle_runtime(exc: RuntimeError):
        if "DATABASE_BUSY" in str(exc):
            return err("Database sedang sibuk melayani transaksi lain. Coba ulang sebentar lagi.", 503)
        return err("Terjadi kesalahan internal server.", 500)

    @app.errorhandler(404)
    def handle_404(_exc):
        return err("Endpoint tidak ditemukan.", 404)

    @app.errorhandler(405)
    def handle_405(_exc):
        return err("Metode HTTP tidak diizinkan.", 405)

    @app.get("/health")
    def health():
        def _check(conn: sqlite3.Connection):
            row = conn.execute("SELECT 1 AS ok").fetchone()
            return bool(row and row["ok"] == 1)

        try:
            db_ok = run_with_retry(_check, app.config["DB_PATH"])
        except Exception:
            return err("Database tidak dapat diakses.", 503)
        return ok({
            "status": "healthy" if db_ok else "unhealthy",
            "service": "advisory-schedule-api",
            "database": "sqlite-wal",
        })

    @app.get("/stats")
    def stats():
        def _q(conn: sqlite3.Connection):
            slot_stats = conn.execute(
                """SELECT
                       COUNT(*) AS total_slots,
                       SUM(CASE WHEN status = 'Available' THEN 1 ELSE 0 END) AS available_slots,
                       SUM(CASE WHEN status = 'Booked' THEN 1 ELSE 0 END) AS booked_slots
                   FROM advisor_slots"""
            ).fetchone()
            appt_stats = conn.execute(
                """SELECT
                       COUNT(*) AS total_appointments,
                       SUM(CASE WHEN status = 'Pending' THEN 1 ELSE 0 END) AS pending,
                       SUM(CASE WHEN status = 'Approved' THEN 1 ELSE 0 END) AS approved,
                       SUM(CASE WHEN status = 'Revision Requested' THEN 1 ELSE 0 END) AS revision_requested,
                       SUM(CASE WHEN status = 'Completed' THEN 1 ELSE 0 END) AS completed
                   FROM appointments"""
            ).fetchone()
            advisors_count = conn.execute("SELECT COUNT(*) AS c FROM advisors").fetchone()["c"]
            return {
                "advisors": advisors_count,
                "total_slots": slot_stats["total_slots"] or 0,
                "available_slots": slot_stats["available_slots"] or 0,
                "booked_slots": slot_stats["booked_slots"] or 0,
                "total_appointments": appt_stats["total_appointments"] or 0,
                "pending": appt_stats["pending"] or 0,
                "approved": appt_stats["approved"] or 0,
                "revision_requested": appt_stats["revision_requested"] or 0,
                "completed": appt_stats["completed"] or 0,
            }

        data = run_with_retry(_q, app.config["DB_PATH"])
        return ok({"stats": data})

    @app.get("/advisors")
    def list_advisors():
        def _q(conn: sqlite3.Connection):
            rows = conn.execute(
                """SELECT a.*,
                          (SELECT COUNT(*) FROM advisor_slots s WHERE s.advisor_id = a.id AND s.status = 'Available') AS available_slots
                   FROM advisors a
                   ORDER BY a.id ASC"""
            ).fetchall()
            return [dict(r) for r in rows]

        advisors = run_with_retry(_q, app.config["DB_PATH"])
        return ok({"advisors": advisors, "total": len(advisors)})

    @app.get("/slots")
    def list_slots():
        status_filter = (request.args.get("status") or "").strip()
        advisor_filter = (request.args.get("advisor_id") or "").strip()

        def _q(conn: sqlite3.Connection):
            clauses: list[str] = []
            params: list[Any] = []
            if status_filter:
                clauses.append("s.status = ?")
                params.append(status_filter)
            if advisor_filter:
                if not advisor_filter.isdigit():
                    return None
                clauses.append("s.advisor_id = ?")
                params.append(int(advisor_filter))
            where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            rows = conn.execute(
                f"""SELECT s.*, a.name AS advisor_name, a.expertise AS advisor_expertise,
                           ap.id AS appointment_id, ap.student_name AS booked_by
                    FROM advisor_slots s
                    JOIN advisors a ON a.id = s.advisor_id
                    LEFT JOIN appointments ap ON ap.slot_id = s.id
                    {where}
                    ORDER BY s.slot_date ASC, s.start_time ASC, s.id ASC""",
                params,
            ).fetchall()
            return [dict(r) for r in rows]

        slots = run_with_retry(_q, app.config["DB_PATH"])
        if slots is None:
            return err("Parameter advisor_id harus berupa angka.", 400)
        return ok({"slots": slots, "total": len(slots)})

    @app.post("/slots")
    def create_slot():
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return err("Body JSON tidak valid.", 400)

        advisor_id = body.get("advisor_id")
        slot_date = str(body.get("slot_date") or "").strip()
        start_time = str(body.get("start_time") or "").strip()
        end_time = str(body.get("end_time") or "").strip()
        mode = str(body.get("mode") or "").strip()
        location = str(body.get("location") or "").strip()

        if not isinstance(advisor_id, int) or advisor_id <= 0:
            return err("advisor_id wajib berupa angka positif.", 400)
        if not is_valid_date(slot_date):
            return err("Format slot_date harus YYYY-MM-DD.", 400)
        if not is_valid_time(start_time) or not is_valid_time(end_time):
            return err("Format start_time dan end_time harus HH:MM.", 400)
        if start_time >= end_time:
            return err("end_time harus lebih besar dari start_time.", 400)
        if mode not in VALID_MODES:
            return err("mode harus 'Online' atau 'Offline'.", 400)
        if not location or len(location) > 200:
            return err("location wajib diisi (maksimal 200 karakter).", 400)

        def _tx(conn: sqlite3.Connection):
            conn.execute("BEGIN IMMEDIATE;")
            adv = conn.execute("SELECT id, name FROM advisors WHERE id = ?", (advisor_id,)).fetchone()
            if not adv:
                conn.execute("ROLLBACK;")
                return ("error", "Dosen pembimbing tidak ditemukan.", 404)

            overlap = conn.execute(
                """SELECT id, start_time, end_time FROM advisor_slots
                   WHERE advisor_id = ? AND slot_date = ?
                     AND start_time < ? AND end_time > ?""",
                (advisor_id, slot_date, end_time, start_time),
            ).fetchone()
            if overlap:
                conn.execute("ROLLBACK;")
                return (
                    "error",
                    f"Slot bentrok dengan jadwal existing {overlap['start_time']}–{overlap['end_time']} pada tanggal {slot_date}.",
                    409,
                )

            now = utc_now()
            try:
                cur = conn.execute(
                    """INSERT INTO advisor_slots
                       (advisor_id, slot_date, start_time, end_time, mode, location, status, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, 'Available', ?)""",
                    (advisor_id, slot_date, start_time, end_time, mode, location, now),
                )
            except sqlite3.IntegrityError:
                conn.execute("ROLLBACK;")
                return ("error", "Slot jadwal duplikat untuk dosen tersebut.", 409)

            row = conn.execute(
                """SELECT s.*, a.name AS advisor_name
                   FROM advisor_slots s
                   JOIN advisors a ON a.id = s.advisor_id
                   WHERE s.id = ?""",
                (cur.lastrowid,),
            ).fetchone()
            conn.execute("COMMIT;")
            return ("ok", dict(row), 201)

        kind, payload, code = run_with_retry(_tx, app.config["DB_PATH"])
        if kind == "error":
            return err(payload, code)
        return ok({"slot": payload, "message": "Slot bimbingan berhasil ditambahkan."}, code)

    @app.delete("/slots/<int:slot_id>")
    def delete_slot(slot_id: int):
        def _tx(conn: sqlite3.Connection):
            conn.execute("BEGIN IMMEDIATE;")
            row = conn.execute("SELECT id, status FROM advisor_slots WHERE id = ?", (slot_id,)).fetchone()
            if not row:
                conn.execute("ROLLBACK;")
                return ("error", "Slot jadwal tidak ditemukan.", 404)
            if row["status"] == "Booked":
                conn.execute("ROLLBACK;")
                return ("error", "Slot sedang dipesan mahasiswa dan tidak dapat dihapus.", 409)
            conn.execute("DELETE FROM advisor_slots WHERE id = ?", (slot_id,))
            conn.execute("COMMIT;")
            return ("ok", slot_id, 200)

        kind, payload, code = run_with_retry(_tx, app.config["DB_PATH"])
        if kind == "error":
            return err(payload, code)
        return ok({"deleted_slot_id": payload, "message": "Slot jadwal berhasil dihapus."})

    @app.get("/appointments")
    def list_appointments():
        status_filter = (request.args.get("status") or "").strip()
        advisor_filter = (request.args.get("advisor_id") or "").strip()
        q = (request.args.get("q") or "").strip().lower()

        def _q(conn: sqlite3.Connection):
            clauses: list[str] = []
            params: list[Any] = []
            if status_filter:
                clauses.append("ap.status = ?")
                params.append(status_filter)
            if advisor_filter:
                if not advisor_filter.isdigit():
                    return None
                clauses.append("ap.advisor_id = ?")
                params.append(int(advisor_filter))
            if q:
                clauses.append("(LOWER(ap.student_name) LIKE ? OR LOWER(ap.student_nim) LIKE ? OR LOWER(ap.thesis_title) LIKE ?)")
                like = f"%{q}%"
                params.extend([like, like, like])
            where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            rows = conn.execute(
                f"""SELECT ap.*,
                           a.name AS advisor_name, a.expertise AS advisor_expertise,
                           s.slot_date, s.start_time, s.end_time, s.mode, s.location,
                           (SELECT COUNT(*) FROM feedback_logs fl WHERE fl.appointment_id = ap.id) AS feedback_count
                    FROM appointments ap
                    JOIN advisors a ON a.id = ap.advisor_id
                    JOIN advisor_slots s ON s.id = ap.slot_id
                    {where}
                    ORDER BY s.slot_date ASC, s.start_time ASC, ap.id DESC""",
                params,
            ).fetchall()
            return [dict(r) for r in rows]

        rows = run_with_retry(_q, app.config["DB_PATH"])
        if rows is None:
            return err("Parameter advisor_id harus berupa angka.", 400)
        return ok({"appointments": rows, "total": len(rows)})

    @app.get("/appointments/<int:appointment_id>")
    def get_appointment(appointment_id: int):
        def _q(conn: sqlite3.Connection):
            row = conn.execute(
                """SELECT ap.*,
                          a.name AS advisor_name, a.expertise AS advisor_expertise,
                          s.slot_date, s.start_time, s.end_time, s.mode, s.location
                   FROM appointments ap
                   JOIN advisors a ON a.id = ap.advisor_id
                   JOIN advisor_slots s ON s.id = ap.slot_id
                   WHERE ap.id = ?""",
                (appointment_id,),
            ).fetchone()
            if not row:
                return None
            logs = conn.execute(
                """SELECT id, prev_status, new_status, note, created_at
                   FROM feedback_logs
                   WHERE appointment_id = ?
                   ORDER BY id DESC""",
                (appointment_id,),
            ).fetchall()
            data = dict(row)
            data["feedback_logs"] = [dict(l) for l in logs]
            return data

        appt = run_with_retry(_q, app.config["DB_PATH"])
        if not appt:
            return err("Pengajuan bimbingan tidak ditemukan.", 404)
        return ok({"appointment": appt})

    @app.post("/appointments")
    def create_appointment():
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return err("Body JSON tidak valid.", 400)

        slot_id = body.get("slot_id")
        student_name = str(body.get("student_name") or "").strip()
        student_nim = str(body.get("student_nim") or "").strip()
        thesis_title = str(body.get("thesis_title") or "").strip()
        chapter = str(body.get("chapter") or "").strip()
        draft_url = str(body.get("draft_url") or "").strip()
        student_notes = str(body.get("student_notes") or "").strip()

        if not isinstance(slot_id, int) or slot_id <= 0:
            return err("slot_id wajib dipilih dan berupa angka positif.", 400)
        if not student_name or len(student_name) > 120:
            return err("student_name wajib diisi (maksimal 120 karakter).", 400)
        if not NIM_RE.match(student_nim):
            return err("student_nim harus berupa 6–15 digit angka.", 400)
        if not thesis_title or len(thesis_title) < 5 or len(thesis_title) > 250:
            return err("thesis_title wajib diisi (5–250 karakter).", 400)
        if chapter not in VALID_CHAPTERS:
            return err("chapter harus salah satu dari: Bab 1, Bab 2, Bab 3, Bab 4, Bab 5.", 400)
        if not is_valid_http_url(draft_url) or len(draft_url) > 500:
            return err("draft_url harus berupa URL valid (http:// atau https://).", 400)
        if len(student_notes) > 500:
            return err("student_notes maksimal 500 karakter.", 400)

        def _tx(conn: sqlite3.Connection):
            conn.execute("BEGIN IMMEDIATE;")
            slot = conn.execute(
                "SELECT id, advisor_id, status FROM advisor_slots WHERE id = ?",
                (slot_id,),
            ).fetchone()
            if not slot:
                conn.execute("ROLLBACK;")
                return ("error", "Slot jadwal bimbingan tidak ditemukan.", 404)

            # Atomic conditional claim prevents double-booking across replicas
            upd = conn.execute(
                "UPDATE advisor_slots SET status = 'Booked' WHERE id = ? AND status = 'Available'",
                (slot_id,),
            )
            if upd.rowcount != 1:
                conn.execute("ROLLBACK;")
                return ("error", "Slot jadwal sudah dipesan mahasiswa lain (anti-double-booking).", 409)

            now = utc_now()
            try:
                cur = conn.execute(
                    """INSERT INTO appointments
                       (slot_id, advisor_id, student_name, student_nim, thesis_title, chapter,
                        draft_url, student_notes, status, advisor_feedback, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Pending', '', ?, ?)""",
                    (slot_id, slot["advisor_id"], student_name, student_nim, thesis_title, chapter, draft_url, student_notes, now, now),
                )
            except sqlite3.IntegrityError:
                conn.execute("ROLLBACK;")
                return ("error", "Slot jadwal sudah terikat pada pengajuan lain.", 409)

            row = conn.execute(
                """SELECT ap.*,
                          a.name AS advisor_name, a.expertise AS advisor_expertise,
                          s.slot_date, s.start_time, s.end_time, s.mode, s.location
                   FROM appointments ap
                   JOIN advisors a ON a.id = ap.advisor_id
                   JOIN advisor_slots s ON s.id = ap.slot_id
                   WHERE ap.id = ?""",
                (cur.lastrowid,),
            ).fetchone()
            conn.execute("COMMIT;")
            return ("ok", dict(row), 201)

        kind, payload, code = run_with_retry(_tx, app.config["DB_PATH"])
        if kind == "error":
            return err(payload, code)
        return ok({"appointment": payload, "message": "Jadwal bimbingan berhasil diajukan."}, code)

    @app.put("/appointments/<int:appointment_id>/feedback")
    def update_feedback(appointment_id: int):
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return err("Body JSON tidak valid.", 400)

        new_status = str(body.get("status") or "").strip()
        feedback = str(body.get("advisor_feedback") or "").strip()

        if new_status not in VALID_FEEDBACK_STATUSES:
            return err("status harus salah satu dari: Approved, Revision Requested, Completed.", 400)
        if new_status == "Revision Requested" and not feedback:
            return err("Catatan revisi (advisor_feedback) wajib diisi saat meminta revisi.", 400)
        if len(feedback) > 1000:
            return err("advisor_feedback maksimal 1000 karakter.", 400)

        def _tx(conn: sqlite3.Connection):
            conn.execute("BEGIN IMMEDIATE;")
            current = conn.execute(
                "SELECT id, status FROM appointments WHERE id = ?",
                (appointment_id,),
            ).fetchone()
            if not current:
                conn.execute("ROLLBACK;")
                return ("error", "Pengajuan bimbingan tidak ditemukan.", 404)

            prev_status = current["status"]
            if prev_status == "Completed":
                conn.execute("ROLLBACK;")
                return ("error", "Pengajuan sudah berstatus Completed dan tidak dapat diubah lagi.", 409)
            if new_status not in ALLOWED_TRANSITIONS.get(prev_status, set()):
                conn.execute("ROLLBACK;")
                return ("error", f"Transisi status dari '{prev_status}' ke '{new_status}' tidak diizinkan.", 409)

            now = utc_now()
            note = feedback or f"Status diperbarui menjadi {new_status}."
            conn.execute(
                """UPDATE appointments
                   SET status = ?, advisor_feedback = ?, updated_at = ?
                   WHERE id = ?""",
                (new_status, note, now, appointment_id),
            )
            conn.execute(
                """INSERT INTO feedback_logs (appointment_id, prev_status, new_status, note, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (appointment_id, prev_status, new_status, note, now),
            )
            row = conn.execute(
                """SELECT ap.*,
                          a.name AS advisor_name, a.expertise AS advisor_expertise,
                          s.slot_date, s.start_time, s.end_time, s.mode, s.location
                   FROM appointments ap
                   JOIN advisors a ON a.id = ap.advisor_id
                   JOIN advisor_slots s ON s.id = ap.slot_id
                   WHERE ap.id = ?""",
                (appointment_id,),
            ).fetchone()
            logs = conn.execute(
                """SELECT id, prev_status, new_status, note, created_at
                   FROM feedback_logs
                   WHERE appointment_id = ?
                   ORDER BY id DESC""",
                (appointment_id,),
            ).fetchall()
            data = dict(row)
            data["feedback_logs"] = [dict(l) for l in logs]
            conn.execute("COMMIT;")
            return ("ok", data, 200)

        kind, payload, code = run_with_retry(_tx, app.config["DB_PATH"])
        if kind == "error":
            return err(payload, code)
        return ok({"appointment": payload, "message": "Status dan feedback dosen berhasil disimpan."})

    @app.delete("/appointments/<int:appointment_id>")
    def delete_appointment(appointment_id: int):
        def _tx(conn: sqlite3.Connection):
            conn.execute("BEGIN IMMEDIATE;")
            row = conn.execute(
                "SELECT id, slot_id, status FROM appointments WHERE id = ?",
                (appointment_id,),
            ).fetchone()
            if not row:
                conn.execute("ROLLBACK;")
                return ("error", "Pengajuan bimbingan tidak ditemukan.", 404)
            if row["status"] == "Completed":
                conn.execute("ROLLBACK;")
                return ("error", "Riwayat bimbingan berstatus Completed tidak dapat dihapus.", 409)

            conn.execute("DELETE FROM appointments WHERE id = ?", (appointment_id,))
            conn.execute("UPDATE advisor_slots SET status = 'Available' WHERE id = ?", (row["slot_id"],))
            conn.execute("COMMIT;")
            return ("ok", {"deleted_id": appointment_id, "released_slot_id": row["slot_id"]}, 200)

        kind, payload, code = run_with_retry(_tx, app.config["DB_PATH"])
        if kind == "error":
            return err(payload, code)
        return ok({**payload, "message": "Pengajuan dibatalkan dan slot kembali tersedia."})

    return app


app = create_app() if os.getenv("SKIP_AUTO_APP") != "1" else None

if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=5000, debug=False)
