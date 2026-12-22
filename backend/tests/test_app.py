import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path

os.environ["SKIP_AUTO_APP"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app  # noqa: E402


class AdvisoryScheduleApiTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_advisory.db"
        self.app = create_app(db_path=self.db_path, auto_init=True)
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_health_and_container_header(self):
        res = self.client.get("/health")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.headers.get("X-Handled-By"))
        data = res.get_json()
        self.assertEqual(data["status"], "healthy")
        self.assertTrue(data["served_by_container_id"])

    def test_seeded_advisors_and_slots(self):
        res = self.client.get("/advisors")
        self.assertEqual(res.status_code, 200)
        self.assertGreaterEqual(res.get_json()["total"], 3)

        slots = self.client.get("/slots?status=Available").get_json()["slots"]
        self.assertGreaterEqual(len(slots), 4)
        self.assertTrue(all(s["status"] == "Available" for s in slots))

    def test_slot_overlap_and_booked_delete_guard(self):
        # Seeded advisor 1 already has 2026-12-26 09:00-09:45 (Booked)
        r_overlap = self.client.post(
            "/slots",
            json={
                "advisor_id": 1,
                "slot_date": "2026-12-26",
                "start_time": "09:15",
                "end_time": "10:00",
                "mode": "Offline",
                "location": "T-301",
            },
        )
        self.assertEqual(r_overlap.status_code, 409)

        # Booked slot cannot be deleted
        booked = self.client.get("/slots?status=Booked").get_json()["slots"][0]
        r_del_booked = self.client.delete(f"/slots/{booked['id']}")
        self.assertEqual(r_del_booked.status_code, 409)

        # Create valid non-overlapping slot then delete it
        r_ok = self.client.post(
            "/slots",
            json={
                "advisor_id": 1,
                "slot_date": "2026-12-30",
                "start_time": "13:00",
                "end_time": "13:45",
                "mode": "Online",
                "location": "https://meet.google.com/new-slot",
            },
        )
        self.assertEqual(r_ok.status_code, 201)
        sid = r_ok.get_json()["slot"]["id"]
        self.assertEqual(self.client.delete(f"/slots/{sid}").status_code, 200)

    def test_booking_validation_and_workflow_lifecycle(self):
        avail_slot = self.client.get("/slots?status=Available").get_json()["slots"][0]

        # Invalid draft URL
        r_bad = self.client.post(
            "/appointments",
            json={
                "slot_id": avail_slot["id"],
                "student_name": "Uji",
                "student_nim": "101012399999",
                "thesis_title": "Judul Uji Coba Valid",
                "chapter": "Bab 1",
                "draft_url": "ftp://invalid.local/doc",
            },
        )
        self.assertEqual(r_bad.status_code, 400)

        # Valid booking
        r_create = self.client.post(
            "/appointments",
            json={
                "slot_id": avail_slot["id"],
                "student_name": "Budi Uji",
                "student_nim": "101012300999",
                "thesis_title": "Implementasi Load Balancer Berbasis Nginx untuk TA",
                "chapter": "Bab 2",
                "draft_url": "https://docs.google.com/document/d/budi-bab2",
                "student_notes": "Siap dicek.",
            },
        )
        self.assertEqual(r_create.status_code, 201)
        appt_id = r_create.get_json()["appointment"]["id"]

        # Double booking same slot -> 409
        r_dup = self.client.post(
            "/appointments",
            json={
                "slot_id": avail_slot["id"],
                "student_name": "Penyelundup",
                "student_nim": "101012300888",
                "thesis_title": "Judul Kedua Pada Slot Sama",
                "chapter": "Bab 1",
                "draft_url": "https://docs.google.com/document/d/dup",
            },
        )
        self.assertEqual(r_dup.status_code, 409)

        # Direct Pending -> Completed is disallowed
        r_skip = self.client.put(
            f"/appointments/{appt_id}/feedback",
            json={"status": "Completed", "advisor_feedback": "Langsung selesai"},
        )
        self.assertEqual(r_skip.status_code, 409)

        # Revision Requested requires feedback text
        r_empty_fb = self.client.put(
            f"/appointments/{appt_id}/feedback",
            json={"status": "Revision Requested", "advisor_feedback": "   "},
        )
        self.assertEqual(r_empty_fb.status_code, 400)

        # Pending -> Revision Requested -> Approved -> Completed
        self.assertEqual(
            self.client.put(
                f"/appointments/{appt_id}/feedback",
                json={"status": "Revision Requested", "advisor_feedback": "Perjelas diagram arsitektur."},
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.put(
                f"/appointments/{appt_id}/feedback",
                json={"status": "Approved", "advisor_feedback": "Diagram sudah oke."},
            ).status_code,
            200,
        )
        r_done = self.client.put(
            f"/appointments/{appt_id}/feedback",
            json={"status": "Completed", "advisor_feedback": "Sesi selesai dengan baik."},
        )
        self.assertEqual(r_done.status_code, 200)
        self.assertEqual(len(r_done.get_json()["appointment"]["feedback_logs"]), 3)

        # Completed is terminal (cannot edit or delete)
        self.assertEqual(
            self.client.put(
                f"/appointments/{appt_id}/feedback",
                json={"status": "Approved", "advisor_feedback": "Ubah lagi"},
            ).status_code,
            409,
        )
        self.assertEqual(self.client.delete(f"/appointments/{appt_id}").status_code, 409)

    def test_delete_releases_slot(self):
        avail_slot = self.client.get("/slots?status=Available").get_json()["slots"][0]
        r_create = self.client.post(
            "/appointments",
            json={
                "slot_id": avail_slot["id"],
                "student_name": "Batal Uji",
                "student_nim": "101012300777",
                "thesis_title": "Pengujian Pembatalan Slot Jadwal",
                "chapter": "Bab 1",
                "draft_url": "https://example.com/draft",
            },
        )
        self.assertEqual(r_create.status_code, 201)
        appt_id = r_create.get_json()["appointment"]["id"]
        self.assertEqual(self.client.delete(f"/appointments/{appt_id}").status_code, 200)

        # Slot is Available again
        slots = {s["id"]: s for s in self.client.get("/slots").get_json()["slots"]}
        self.assertEqual(slots[avail_slot["id"]]["status"], "Available")
        # Deleting missing -> 404
        self.assertEqual(self.client.delete(f"/appointments/{appt_id}").status_code, 404)

    def test_concurrent_booking_race_atomic(self):
        avail_slot = self.client.get("/slots?status=Available").get_json()["slots"][0]
        barrier = threading.Barrier(10)
        statuses: list[int] = []
        lock = threading.Lock()

        def attempt(idx: int):
            c = self.app.test_client()
            barrier.wait()
            r = c.post(
                "/appointments",
                json={
                    "slot_id": avail_slot["id"],
                    "student_name": f"Mahasiswa {idx}",
                    "student_nim": f"10101230010{idx}",
                    "thesis_title": f"Judul Konkurensi Pengujian Ke-{idx}",
                    "chapter": "Bab 3",
                    "draft_url": f"https://example.com/draft-{idx}",
                },
            )
            with lock:
                statuses.append(r.status_code)

        threads = [threading.Thread(target=attempt, args=(i,)) for i in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(statuses.count(201), 1, f"Expected exactly 1x 201, got {statuses}")
        self.assertEqual(statuses.count(409), 9, f"Expected exactly 9x 409, got {statuses}")


if __name__ == "__main__":
    unittest.main()
