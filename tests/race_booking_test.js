import http from "k6/http";
import { check } from "k6";
import { Counter } from "k6/metrics";

/**
 * Concurrency / Anti-Double-Booking race test.
 * Creates one fresh Available slot in setup(), fires 10 simultaneous POST /api/appointments
 * against it, and asserts EXACTLY 1x HTTP 201 and 9x HTTP 409 Conflict.
 */
const BASE_URL = __ENV.BASE_URL || "http://nginx:80";
const createdCount = new Counter("booking_created");
const conflictCount = new Counter("booking_conflict");

export const options = {
  scenarios: {
    race_booking: {
      executor: "per-vu-iterations",
      vus: 10,
      iterations: 1,
      maxDuration: "30s",
    },
  },
  thresholds: {
    booking_created: ["count==1"],
    booking_conflict: ["count==9"],
    http_req_failed: ["rate==0"],
  },
};

export function setup() {
  const slotPayload = JSON.stringify({
    advisor_id: 1,
    slot_date: "2027-01-15",
    start_time: "15:00",
    end_time: "15:45",
    mode: "Online",
    location: "https://meet.google.com/k6-race-test",
  });
  const res = http.post(`${BASE_URL}/api/slots`, slotPayload, {
    headers: { "Content-Type": "application/json" },
  });
  if (res.status !== 201) {
    throw new Error(`Setup failed to create test slot: HTTP ${res.status} ${res.body}`);
  }
  return { slotId: res.json("slot.id") };
}

export default function (data) {
  // Treat both 201 (winner) and 409 (expected anti-double-booking rejection) as non-error HTTP responses
  const expected = http.expectedStatuses(201, 409);
  const payload = JSON.stringify({
    slot_id: data.slotId,
    student_name: `Race VU ${__VU}`,
    student_nim: `1010123900${String(__VU).padStart(2, "0")}`,
    thesis_title: `Uji Race Condition Anti-Double-Booking VU-${__VU}`,
    chapter: "Bab 4",
    draft_url: `https://example.com/race-vu-${__VU}`,
    student_notes: "Automated k6 race test",
  });
  const res = http.post(`${BASE_URL}/api/appointments`, payload, {
    headers: { "Content-Type": "application/json" },
    responseCallback: expected,
  });

  if (res.status === 201) createdCount.add(1);
  if (res.status === 409) conflictCount.add(1);

  check(res, {
    "status is 201 or 409": (r) => r.status === 201 || r.status === 409,
  });
}

export function teardown(data) {
  const listRes = http.get(`${BASE_URL}/api/appointments`);
  if (listRes.status === 200) {
    const appts = listRes.json("appointments") || [];
    for (const ap of appts) {
      if (ap.slot_id === data.slotId) {
        http.del(`${BASE_URL}/api/appointments/${ap.id}`);
      }
    }
  }
  http.del(`${BASE_URL}/api/slots/${data.slotId}`);
}
