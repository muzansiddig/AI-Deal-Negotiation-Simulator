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


def test_m2_customers_inbox_fsm_concurrency_leads_and_rls():
    org_a, headers_a = _register_org("m2-a", "Nexa Alpha")
    org_b, headers_b = _register_org("m2-b", "Nexa Beta")

    # 1. Org A creates Customer with VERIFIED attribute + links Telegram identity
    cust_res = client.post(
        "/api/v1/customers",
        headers=headers_a,
        json={
            "display_name": "Nadia Al-Harbi",
            "email": "nadia@enterprise.example.com",
            "phone": "+971500000001",
            "attributes": {
                "annual_budget": {"value": "$120,000", "provenance": "VERIFIED", "confidence": 1.0}
            },
            "tags": ["enterprise"],
        },
    )
    assert cust_res.status_code == 201, cust_res.text
    cust_id = cust_res.json()["id"]

    # Attempt AI_INFERRED overwrite -> VERIFIED must remain intact!
    patch_res = client.patch(
        f"/api/v1/customers/{cust_id}",
        headers=headers_a,
        json={
            "attributes": {
                "annual_budget": {"value": "$50,000", "provenance": "AI_INFERRED", "confidence": 0.4}
            }
        },
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["attributes"]["annual_budget"]["value"] == "$120,000"
    assert patch_res.json()["attributes"]["annual_budget"]["provenance"] == "VERIFIED"

    ident_res = client.post(
        f"/api/v1/customers/{cust_id}/identities",
        headers=headers_a,
        json={"provider": "TELEGRAM", "external_sender_id": f"tg_{uuid.uuid4().hex[:8]}", "display_handle": "@nadia"},
    )
    assert ident_res.status_code == 201

    # 2. Create Conversation + Messages (including idempotent external_message_id & internal note)
    conv_res = client.post(
        "/api/v1/conversations",
        headers=headers_a,
        json={
            "customer_id": cust_id,
            "provider": "TELEGRAM",
            "interaction_type": "PRIVATE_MESSAGE",
            "subject": "Enterprise 2027 Renewal",
            "priority": "HIGH",
            "initial_message": "We need pricing for 200 seats.",
            "initial_sender_type": "CUSTOMER",
        },
    )
    assert conv_res.status_code == 201, conv_res.text
    conv_id = conv_res.json()["id"]
    assert conv_res.json()["version"] == 1

    ext_id = f"ext_{uuid.uuid4().hex[:8]}"
    m1 = client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        headers=headers_a,
        json={"content": "Sharing tier sheet now.", "sender_type": "HUMAN_AGENT", "message_type": "TEXT", "external_message_id": ext_id},
    )
    assert m1.status_code == 201
    # Duplicate external_message_id is idempotent (returns same message id)
    m1_dup = client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        headers=headers_a,
        json={"content": "Sharing tier sheet now.", "sender_type": "HUMAN_AGENT", "message_type": "TEXT", "external_message_id": ext_id},
    )
    assert m1_dup.status_code == 201
    assert m1_dup.json()["id"] == m1.json()["id"]

    # Internal note
    note_res = client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        headers=headers_a,
        json={"content": "Internal: floor price is $95k.", "sender_type": "HUMAN_AGENT", "message_type": "INTERNAL_NOTE"},
    )
    assert note_res.status_code == 201

    # 3. Validated FSM transitions & Optimistic Concurrency Check (409 on stale version)
    detail = client.get(f"/api/v1/conversations/{conv_id}", headers=headers_a).json()
    cur_ver = detail["conversation"]["version"]

    stale = client.post(
        f"/api/v1/conversations/{conv_id}/status",
        headers=headers_a,
        json={"status": "CLOSED", "expected_version": 1},
    )
    assert stale.status_code == 409

    closed = client.post(
        f"/api/v1/conversations/{conv_id}/status",
        headers=headers_a,
        json={"status": "CLOSED", "expected_version": cur_ver, "reason": "Resolved by call"},
    )
    assert closed.status_code == 200
    closed_ver = closed.json()["version"]

    # Illegal transition: CLOSED -> RESOLVED must fail with 422
    illegal = client.post(
        f"/api/v1/conversations/{conv_id}/status",
        headers=headers_a,
        json={"status": "RESOLVED", "expected_version": closed_ver},
    )
    assert illegal.status_code == 422

    # 4. Deterministic Lead Creation & Scoring (email + phone + telegram = 3 verified channels -> +10)
    lead_res = client.post(
        "/api/v1/leads",
        headers=headers_a,
        json={
            "customer_id": cust_id,
            "conversation_id": conv_id,
            "estimated_value": 90000,
            "has_confirmed_budget": True,
            "is_decision_maker": True,
            "has_clear_need": True,
            "timeline_days": 20,
        },
    )
    assert lead_res.status_code == 201, lead_res.text
    assert lead_res.json()["qualification_score"] == 100
    assert lead_res.json()["status"] == "QUALIFIED"
    assert len(lead_res.json()["score_breakdown"]) == 6

    # 5. Cross-Tenant Isolation Proof (API + Direct PostgreSQL RLS)
    assert client.get(f"/api/v1/customers/{cust_id}", headers=headers_b).status_code == 404
    assert client.get(f"/api/v1/conversations/{conv_id}", headers=headers_b).status_code == 404
    assert client.get("/api/v1/leads", headers=headers_b).json()["total"] == 0

    with SessionLocal() as db:
        clear_db_tenant_context(db)
        for tbl in ("customers", "customer_identities", "conversations", "messages", "conversation_events", "leads"):
            assert db.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar_one() == 0

        set_db_tenant_context(db, organization_id=uuid.UUID(org_b["active_organization_id"]))
        for tbl in ("customers", "customer_identities", "conversations", "messages", "conversation_events", "leads"):
            assert db.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar_one() == 0

        set_db_tenant_context(db, organization_id=uuid.UUID(org_a["active_organization_id"]))
        assert db.execute(text("SELECT COUNT(*) FROM customers")).scalar_one() >= 1
        assert db.execute(text("SELECT COUNT(*) FROM conversations")).scalar_one() >= 1
        assert db.execute(text("SELECT COUNT(*) FROM leads")).scalar_one() >= 1
