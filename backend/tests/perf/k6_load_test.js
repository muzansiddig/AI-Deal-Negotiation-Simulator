// Phase 6: k6 Load, Stress & Spike Test Suite for NexaNegotiation API
// Run against a live staging or Docker instance:
//   k6 run -e BASE_URL=http://localhost:8001 backend/tests/perf/k6_load_test.js

import http from 'k6/http';
import { check, sleep } from 'k6';

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8001';

export const options = {
  scenarios: {
    baseline_health_and_auth: {
      executor: 'ramping-vus',
      startVUs: 2,
      stages: [
        { duration: '30s', target: 10 },
        { duration: '60s', target: 25 },
        { duration: '30s', target: 0 },
      ],
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.005'],
    http_req_duration: ['p(50)<100', 'p(95)<300', 'p(99)<800'],
  },
};

export function setup() {
  const suffix = Math.floor(Math.random() * 1e9);
  const res = http.post(
    `${BASE_URL}/api/v1/auth/register`,
    JSON.stringify({
      email: `k6-load-${suffix}@example.com`,
      password: 'Password123!',
      full_name: 'K6 Load Runner',
      organization_name: `K6 Perf Org ${suffix}`,
    }),
    { headers: { 'Content-Type': 'application/json' } }
  );
  check(res, { 'setup register 201': (r) => r.status === 201 });
  const body = res.json();
  return {
    token: body.access_token,
    orgId: body.active_organization_id,
  };
}

export default function (data) {
  const headers = {
    Authorization: `Bearer ${data.token}`,
    'X-Organization-Id': data.orgId,
    'Content-Type': 'application/json',
  };

  const health = http.get(`${BASE_URL}/api/v1/health`);
  check(health, { 'health 200': (r) => r.status === 200 });

  const orgRes = http.get(`${BASE_URL}/api/v1/organizations/current`, { headers });
  check(orgRes, { 'org current 200': (r) => r.status === 200 });

  const analyticsRes = http.get(`${BASE_URL}/api/v1/analytics/overview?days=30`, { headers });
  check(analyticsRes, { 'analytics 200': (r) => r.status === 200 });

  sleep(0.5);
}
