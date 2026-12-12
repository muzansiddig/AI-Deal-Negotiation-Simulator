import uuid

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.infrastructure.db.session import SessionLocal, clear_db_tenant_context, set_db_tenant_context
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


def test_m3_multi_issue_deals_live_vs_simulation_concurrency_and_rls():
    org_a, headers_a = _register_org("m3-a", "Negotiator Alpha")
    org_b, headers_b = _register_org("m3-b", "Negotiator Beta")

    # Raise Org A max_discount_pct to 20% so we can test both compliant & violating offers
    pol = client.put(
        "/api/v1/organizations/current/policy",
        headers=headers_a,
        json={
            "autonomy_mode": "SUPERVISED_AUTONOMY",
            "max_discount_pct": 20.0,
            "min_margin_pct": 25.0,
            "require_human_approval_above_discount_pct": 8.0,
            "approved_tone": "PROFESSIONAL",
            "restricted_commitments": [],
            "escalation_rules": {},
        },
    )
    assert pol.status_code == 200

    cust_id = client.post(
        "/api/v1/customers",
        headers=headers_a,
        json={"display_name": "Global Logistics Inc", "email": "buyer@globallog.example.com"},
    ).json()["id"]

    # 1. Create Multi-Issue Deal (Price 60% + Payment Terms 25% + Delivery Threshold 15%)
    deal_res = client.post(
        "/api/v1/deals",
        headers=headers_a,
        json={
            "customer_id": cust_id,
            "title": "Annual Fleet Platform Contract",
            "our_role": "SELLER",
            "currency": "USD",
            "issues": [
                {
                    "issue_key": "price",
                    "label": "Price",
                    "issue_type": "NUMERIC",
                    "direction": "HIGHER_IS_BETTER",
                    "weight": 0.60,
                    "utility_curve": "LINEAR",
                    "target_value": 100000,
                    "reservation_value": 82000,
                    "hard_min": 82000,
                },
                {
                    "issue_key": "payment_terms",
                    "label": "Payment Terms",
                    "issue_type": "CATEGORICAL",
                    "direction": "HIGHER_IS_BETTER",
                    "weight": 0.25,
                    "utility_curve": "CATEGORICAL",
                    "target_value": "ANNUAL_UPFRONT",
                    "reservation_value": "NET_60",
                    "curve_params": {"scores": {"ANNUAL_UPFRONT": 1.0, "NET_30": 0.7, "NET_60": 0.3}},
                },
                {
                    "issue_key": "delivery_days",
                    "label": "Delivery Days",
                    "issue_type": "NUMERIC",
                    "direction": "LOWER_IS_BETTER",
                    "weight": 0.15,
                    "utility_curve": "THRESHOLD",
                    "target_value": 14,
                    "reservation_value": 30,
                    "hard_min": 1,
                    "hard_max": 30,
                    "curve_params": {"threshold": 30, "below_utility": 0.0},
                },
            ],
        },
    )
    assert deal_res.status_code == 201, deal_res.text
    deal_id = deal_res.json()["id"]

    # 2. Start SIMULATION session -> ZOPA is CALCULATED from sim config, opponent responds automatically,
    #    and closing SIMULATION must NOT mutate live Deal status!
    sim_res = client.post(
        f"/api/v1/deals/{deal_id}/negotiations",
        headers=headers_a,
        json={
            "mode": "SIMULATION",
            "batna_utility": 0.35,
            "max_rounds": 8,
            "opponent_sim_config": {
                "style": "COLLABORATIVE",
                "difficulty": "EASY",
                "patience_rounds": 6,
                "acceptance_utility_threshold": 0.50,
            },
        },
    )
    assert sim_res.status_code == 201, sim_res.text
    sim_id = sim_res.json()["id"]

    sim_ws = client.get(f"/api/v1/negotiations/{sim_id}", headers=headers_a).json()
    # Opponent's secret reservation value MUST stay hidden during active simulation (no answer-key leak!)
    assert sim_ws["zopa"]["status"] == "INSUFFICIENT_DATA"
    assert sim_ws["zopa"]["zopa_exists"] is None
    assert len(sim_ws["strategies"]) == 5

    # Submit feasible offer in simulation -> opponent responds
    sim_offer = client.post(
        f"/api/v1/negotiations/{sim_id}/offers",
        headers=headers_a,
        json={
            "actor": "OUR_TEAM",
            "terms": {"price": 92000, "payment_terms": "NET_30", "delivery_days": 20},
            "message_text": "Opening simulated offer.",
            "expected_version": 1,
        },
    )
    assert sim_offer.status_code == 201, sim_offer.text
    assert sim_offer.json()["opponent_round"] is not None

    # Conclude simulation if still active, then verify ZOPA debrief IS revealed post-session
    if sim_offer.json()["session"]["state"] not in ("ACCEPTED", "REJECTED", "DEADLOCK", "EXPIRED", "CANCELLED"):
        client.post(
            f"/api/v1/negotiations/{sim_id}/reject",
            headers=headers_a,
            json={"expected_version": sim_offer.json()["session"]["version"], "reason": "End practice"},
        )
    sim_ws_debrief = client.get(f"/api/v1/negotiations/{sim_id}", headers=headers_a).json()
    assert sim_ws_debrief["zopa"]["status"] in ("CALCULATED", "NO_ZOPA")
    assert sim_ws_debrief["zopa"]["source_basis"] == "KNOWN_SIMULATION"

    # Live deal status must still be ACTIVE even if simulation ends
    deal_check = client.get(f"/api/v1/deals/{deal_id}", headers=headers_a).json()
    assert deal_check["status"] == "ACTIVE"

    # 3. Start LIVE session -> ZOPA must honestly report INSUFFICIENT_DATA!
    live_res = client.post(
        f"/api/v1/deals/{deal_id}/negotiations",
        headers=headers_a,
        json={"mode": "LIVE", "batna_utility": 0.35, "max_rounds": 10},
    )
    assert live_res.status_code == 201
    live_id = live_res.json()["id"]

    live_ws = client.get(f"/api/v1/negotiations/{live_id}", headers=headers_a).json()
    assert live_ws["zopa"]["status"] == "INSUFFICIENT_DATA"
    assert live_ws["zopa"]["zopa_exists"] is None

    # Hard-constraint violation by OUR_TEAM must be rejected with 422
    bad_offer = client.post(
        f"/api/v1/negotiations/{live_id}/offers",
        headers=headers_a,
        json={
            "actor": "OUR_TEAM",
            "terms": {"price": 75000, "payment_terms": "NET_30", "delivery_days": 20},
            "expected_version": 1,
        },
    )
    assert bad_offer.status_code == 422

    # Valid offer succeeds and bumps version to 2
    ok_offer = client.post(
        f"/api/v1/negotiations/{live_id}/offers",
        headers=headers_a,
        json={
            "actor": "OUR_TEAM",
            "terms": {"price": 94000, "payment_terms": "ANNUAL_UPFRONT", "delivery_days": 14},
            "expected_version": 1,
        },
    )
    assert ok_offer.status_code == 201
    assert ok_offer.json()["session"]["version"] == 2

    # Stale expected_version=1 must fail with 409 CONFLICT
    stale = client.post(
        f"/api/v1/negotiations/{live_id}/accept",
        headers=headers_a,
        json={"expected_version": 1},
    )
    assert stale.status_code == 409

    # Accept with valid version=2 transitions LIVE deal to WON & creates deterministic evaluation
    acc = client.post(
        f"/api/v1/negotiations/{live_id}/accept",
        headers=headers_a,
        json={"expected_version": 2, "note": "Signed order form"},
    )
    assert acc.status_code == 200
    assert acc.json()["session"]["state"] == "ACCEPTED"
    assert acc.json()["evaluation"]["deterministic_metrics"]["outcome_vs_target_pct"] == 94.0

    assert client.get(f"/api/v1/deals/{deal_id}", headers=headers_a).json()["status"] == "WON"

    # 4. Cross-Tenant Isolation Proof (API + Direct PostgreSQL RLS on all 5 new tables)
    assert client.get(f"/api/v1/deals/{deal_id}", headers=headers_b).status_code == 404
    assert client.get(f"/api/v1/negotiations/{live_id}", headers=headers_b).status_code == 404

    with SessionLocal() as db:
        clear_db_tenant_context(db)
        for tbl in ("deals", "deal_issues", "negotiation_sessions", "negotiation_rounds", "negotiation_evaluations"):
            assert db.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar_one() == 0

        set_db_tenant_context(db, organization_id=uuid.UUID(org_b["active_organization_id"]))
        for tbl in ("deals", "deal_issues", "negotiation_sessions", "negotiation_rounds", "negotiation_evaluations"):
            assert db.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar_one() == 0

        set_db_tenant_context(db, organization_id=uuid.UUID(org_a["active_organization_id"]))
        assert db.execute(text("SELECT COUNT(*) FROM deals")).scalar_one() >= 1
        assert db.execute(text("SELECT COUNT(*) FROM negotiation_sessions")).scalar_one() >= 2
        assert db.execute(text("SELECT COUNT(*) FROM negotiation_evaluations")).scalar_one() >= 1
