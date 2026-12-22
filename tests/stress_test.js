import http from "k6/http";
import { check, sleep } from "k6";

/**
 * Read-heavy realistic API benchmark for Thesis Advisory Scheduling App.
 * Compares 1 backend replica vs N (2-3) backend replicas behind Nginx Round Robin.
 * Run via grafana/k6 container on Docker network `app-net`:
 *   docker run --rm --network app-net -v "${PWD}/tests:/tests" grafana/k6 run /tests/stress_test.js
 */
const BASE_URL = __ENV.BASE_URL || "http://nginx:80";
const PEAK_VUS = Number(__ENV.PEAK_VUS || 60);

export const options = {
  stages: [
    { duration: "5s", target: 10 },        // warmup
    { duration: "10s", target: 25 },       // ramp-up
    { duration: "20s", target: PEAK_VUS }, // ramp to peak
    { duration: "20s", target: PEAK_VUS }, // steady load
    { duration: "10s", target: 0 },        // ramp-down
  ],
  thresholds: {
    http_req_failed: ["rate<0.01"],
    http_req_duration: ["p(95)<300"],
    checks: ["rate>0.99"],
  },
  summaryTrendStats: ["avg", "min", "med", "p(90)", "p(95)", "max"],
};

const ENDPOINTS = [
  "/api/appointments",
  "/api/slots?status=Available",
  "/api/slots",
  "/api/advisors",
  "/api/stats",
  "/api/health",
];

export default function () {
  const path = ENDPOINTS[Math.floor(Math.random() * ENDPOINTS.length)];
  const res = http.get(`${BASE_URL}${path}`);

  check(res, {
    "status is 200": (r) => r.status === 200,
    "has X-Handled-By header": (r) => Boolean(r.headers["X-Handled-By"] || r.headers["x-handled-by"]),
    "has served_by_container_id": (r) => {
      try {
        return Boolean(r.json("served_by_container_id"));
      } catch {
        return false;
      }
    },
  });

  sleep(0.15);
}
