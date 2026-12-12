"""Phase 5 live PostgreSQL 16 RLS integration tests: MCP server, simulation scorecard, and /metrics."""

import uuid

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _register_org(prefix: str, org_name: str) -> tuple[dict, dict]:
    email = f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "full_name": f"{prefix.title()} Owner",
            "organization_name": org_name,
        },
    )
    assert res.status_code == 201, res.text
    data = res.json()
    headers = {
        "Authorization": f"Bearer {data['access_token']}",
        "X-Organization-Id": data["active_organization_id"],
    }
    return data, headers


def _create_procurement_deal(headers: dict) -> str:
    cust_id = client.post(
        "/api/v1/customers",
        headers=headers,
        json={"display_name": "Gulf Industrial Supply", "email": "sales@gulf-supply.example.com"},
    ).json()["id"]
    deal = client.post(
        "/api/v1/deals",
        headers=headers,
        json={
            "customer_id": cust_id,
            "title": "Q4 Hydraulic Valves Procurement",
            "our_role": "BUYER",
            "currency": "SAR",
            "issues": [
                {
                    "issue_key": "unit_price",
                    "label": "Unit Price",
                    "issue_type": "NUMERIC",
                    "direction": "LOWER_IS_BETTER",
                    "weight": 0.70,
                    "utility_curve": "LINEAR",
                    "target_value": 100,
                    "reservation_value": 120,
                    "hard_min": 80,
                    "hard_max": 120,
                },
                {
                    "issue_key": "delivery_days",
                    "label": "Delivery Days",
                    "issue_type": "NUMERIC",
                    "direction": "LOWER_IS_BETTER",
                    "weight": 0.30,
                    "utility_curve": "LINEAR",
                    "target_value": 7,
                    "reservation_value": 21,
                    "hard_min": 1,
                    "hard_max": 21,
                },
            ],
        },
    )
    assert deal.status_code == 201, deal.text
    return deal.json()["id"]


def test_phase5_mcp_read_only_tenant_rls_scorecard_and_metrics():
    _, headers_a = _register_org("p5-a", "Phase5 Alpha Corp")
    _, headers_b = _register_org("p5-b", "Phase5 Beta Corp")

    # 1. Unauthenticated MCP call is rejected
    unauth = client.post("/api/v1/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert unauth.status_code == 401

    # 2. Create deal + LIVE session + SIMULATION session (HARD persona) under Org A
    deal_id = _create_procurement_deal(headers_a)

    live_sess = client.post(
        f"/api/v1/deals/{deal_id}/negotiations",
        headers=headers_a,
        json={
            "mode": "LIVE",
            "batna_utility": 0.30,
            "batna_description": "Alternate domestic vendor",
            "max_rounds": 6,
        },
    )
    assert live_sess.status_code == 201, live_sess.text
    live_session_id = live_sess.json()["id"]

    sim_sess = client.post(
        f"/api/v1/deals/{deal_id}/negotiations",
        headers=headers_a,
        json={
            "mode": "SIMULATION",
            "batna_utility": 0.30,
            "batna_description": "Training benchmark",
            "max_rounds": 6,
            "opponent_sim_config": {
                "style": "HARDLINER",
                "difficulty": "HARD",
                "patience_rounds": 4,
                "acceptance_utility_threshold": 0.72,
            },
        },
    )
    assert sim_sess.status_code == 201, sim_sess.text
    sim_session_id = sim_sess.json()["id"]

    # 3. MCP tools/list + evaluate_offer + compute_zopa + list_strategies for Org A
    tools_get = client.get("/api/v1/mcp/tools", headers=headers_a)
    assert tools_get.status_code == 200
    assert tools_get.json()["read_only"] is True
    assert len(tools_get.json()["tools"]) == 3

    eval_res = client.post(
        "/api/v1/mcp",
        headers=headers_a,
        json={
            "jsonrpc": "2.0",
            "id": "eval-1",
            "method": "tools/call",
            "params": {
                "name": "evaluate_offer",
                "arguments": {
                    "deal_id": deal_id,
                    "terms": {"unit_price": 105, "delivery_days": 10},
                    "batna_utility": 0.3,
                },
            },
        },
    )
    assert eval_res.status_code == 200, eval_res.text
    sc = eval_res.json()["result"]["structuredContent"]
    assert sc["is_feasible"] is True
    assert sc["currency"] == "SAR"
    assert 0.5 < float(sc["total_utility"]) < 1.0

    zopa_live = client.post(
        "/api/v1/mcp",
        headers=headers_a,
        json={
            "jsonrpc": "2.0",
            "id": "zopa-live",
            "method": "tools/call",
            "params": {"name": "compute_zopa", "arguments": {"session_id": live_session_id}},
        },
    )
    assert zopa_live.status_code == 200
    assert zopa_live.json()["result"]["structuredContent"]["zopa"]["status"] == "INSUFFICIENT_DATA"

    strat_res = client.post(
        "/api/v1/mcp",
        headers=headers_a,
        json={
            "jsonrpc": "2.0",
            "id": "strat-1",
            "method": "tools/call",
            "params": {"name": "list_strategies", "arguments": {"session_id": sim_session_id}},
        },
    )
    assert strat_res.status_code == 200
    assert len(strat_res.json()["result"]["structuredContent"]["strategies"]) >= 3

    # 4. Cross-tenant RLS isolation via MCP: Org B cannot access Org A's deal or session
    cross_deal = client.post(
        "/api/v1/mcp",
        headers=headers_b,
        json={
            "jsonrpc": "2.0",
            "id": "cross-1",
            "method": "tools/call",
            "params": {
                "name": "evaluate_offer",
                "arguments": {"deal_id": deal_id, "terms": {"unit_price": 105, "delivery_days": 10}},
            },
        },
    )
    assert cross_deal.status_code == 200
    assert cross_deal.json()["error"]["data"]["status"] == 404

    cross_sess = client.post(
        "/api/v1/mcp",
        headers=headers_b,
        json={
            "jsonrpc": "2.0",
            "id": "cross-2",
            "method": "tools/call",
            "params": {"name": "compute_zopa", "arguments": {"session_id": sim_session_id}},
        },
    )
    assert cross_sess.status_code == 200
    assert cross_sess.json()["error"]["data"]["status"] == 404

    # 5. Submit offer in SIMULATION session -> triggers HARD persona opponent -> retrieve scorecard
    offer_res = client.post(
        f"/api/v1/negotiations/{sim_session_id}/offers",
        headers=headers_a,
        json={
            "actor": "OUR_TEAM",
            "terms": {"unit_price": 102, "delivery_days": 10},
            "message_text": "Initial target offer",
            "expected_version": 1,
        },
    )
    assert offer_res.status_code == 201, offer_res.text
    opp_round = offer_res.json()["opponent_round"]
    assert opp_round is not None
    assert "Hardliner Sole-Source Distributor" in opp_round["message_text"]

    scorecard_res = client.get(f"/api/v1/negotiations/{sim_session_id}/scorecard", headers=headers_a)
    assert scorecard_res.status_code == 200, scorecard_res.text
    scorecard = scorecard_res.json()
    assert scorecard["mode"] == "SIMULATION"
    assert scorecard["difficulty"] == "HARD"
    assert scorecard["grade"] in {"A", "B", "C", "D", "F"}
    assert len(scorecard["coaching_feedback"]) >= 1

    # 6. LIVE session MUST reject simulation scorecard (strict LIVE vs SIMULATION segregation)
    live_scorecard = client.get(f"/api/v1/negotiations/{live_session_id}/scorecard", headers=headers_a)
    assert live_scorecard.status_code == 422
    assert "SIMULATION_ONLY_FEATURE" in live_scorecard.text

    # 7. Prometheus /metrics endpoint & health telemetry field
    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert "telemetry" in health.json()

    metrics_res = client.get("/metrics")
    assert metrics_res.status_code == 200
    assert "text/plain" in metrics_res.headers["content-type"]
    body = metrics_res.text
    assert "nexa_http_requests_total" in body
    assert "nexa_http_request_duration_seconds_bucket" in body
    assert "/api/v1/negotiations/{id}/scorecard" in body
