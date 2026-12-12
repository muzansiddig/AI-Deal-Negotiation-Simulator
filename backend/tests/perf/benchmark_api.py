"""Real HTTP + PostgreSQL 16 latency benchmark for NexaNegotiation core endpoints.

Measures actual P50, P95, P99 response times in milliseconds against live PostgreSQL RLS.
Run inside `nexa-backend-test`: `python tests/perf/benchmark_api.py`
"""

import json
import statistics
import time
import uuid

from fastapi.testclient import TestClient

from app.main import app


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(round((p / 100.0) * (len(sorted_vals) - 1)))))
    return round(sorted_vals[idx], 2)


def run_benchmark(iterations: int = 50) -> dict:
    client = TestClient(app)

    # Provision benchmark tenant
    email = f"perf-{uuid.uuid4().hex[:8]}@example.com"
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "full_name": "Perf Bench",
            "organization_name": "Perf Benchmark Org",
        },
    )
    assert reg.status_code == 201, reg.text
    auth = reg.json()
    headers = {
        "Authorization": f"Bearer {auth['access_token']}",
        "X-Organization-Id": auth["active_organization_id"],
    }

    # Connect Telegram account for webhook benchmark
    conn = client.post(
        "/api/v1/channels/accounts",
        headers=headers,
        json={
            "provider": "TELEGRAM",
            "display_name": "Perf Bot",
            "bot_token": "444555666:CCHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw",
        },
    )
    assert conn.status_code == 201, conn.text
    account_id = conn.json()["account"]["id"]
    secret = conn.json()["webhook_secret_once"]

    results = {}

    def measure(name: str, fn) -> None:
        samples = []
        for i in range(iterations):
            t0 = time.perf_counter()
            res = fn(i)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            assert res.status_code in (200, 201), f"{name} failed: {res.status_code} {res.text}"
            samples.append(elapsed_ms)
        samples.sort()
        results[name] = {
            "iterations": iterations,
            "min_ms": round(samples[0], 2),
            "p50_ms": _percentile(samples, 50),
            "p95_ms": _percentile(samples, 95),
            "p99_ms": _percentile(samples, 99),
            "mean_ms": round(statistics.mean(samples), 2),
        }

    measure("GET /api/v1/health", lambda _: client.get("/api/v1/health"))
    measure(
        "GET /api/v1/organizations/current (JWT + RLS)",
        lambda _: client.get("/api/v1/organizations/current", headers=headers),
    )
    measure(
        "POST /api/v1/webhooks/telegram/{id} (Secret Verify + RLS + Upsert)",
        lambda i: client.post(
            f"/api/v1/webhooks/telegram/{account_id}",
            headers={"X-Telegram-Bot-Api-Secret-Token": secret},
            json={
                "update_id": 500000 + i,
                "message": {
                    "message_id": 1000 + i,
                    "date": 1730005000 + i,
                    "from": {"id": 90000 + (i % 5), "first_name": f"Lead{i % 5}"},
                    "chat": {"id": 90000 + (i % 5), "type": "private"},
                    "text": f"Benchmark inquiry message #{i}",
                },
            },
        ),
    )
    measure(
        "GET /api/v1/analytics/overview (Full RLS SQL Aggregation)",
        lambda _: client.get("/api/v1/analytics/overview?days=30", headers=headers),
    )

    return results


if __name__ == "__main__":
    summary = run_benchmark(iterations=40)
    print(json.dumps(summary, indent=2))
