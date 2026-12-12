import uuid

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.infrastructure.db.session import SessionLocal, clear_db_tenant_context, set_db_tenant_context
from app.main import app

client = TestClient(app)
SAMPLE_BOT_TOKEN = "987654321:BBHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw"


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


def test_m5_telegram_connect_webhook_security_idempotency_rls_and_persisted_analytics():
    org_a, headers_a = _register_org("m5-a", "Channel Alpha")
    org_b, headers_b = _register_org("m5-b", "Channel Beta")

    # 1. Capabilities reflect honest status (Telegram/WhatsApp/Email READY, Instagram INTERFACE_ONLY)
    cap_res = client.get("/api/v1/channels/capabilities", headers=headers_a)
    assert cap_res.status_code == 200
    caps = {c["provider"]: c for c in cap_res.json()}
    assert caps["TELEGRAM"]["implementation_status"] == "PRODUCTION_READY"
    assert caps["WHATSAPP"]["implementation_status"] == "PRODUCTION_READY"
    assert caps["EMAIL"]["implementation_status"] == "PRODUCTION_READY"
    assert caps["INSTAGRAM"]["implementation_status"] == "ADAPTER_INTERFACE_ONLY"

    # Attempting to connect stubbed Instagram provider (or WhatsApp with missing credentials) returns 422
    ig_res = client.post(
        "/api/v1/channels/accounts",
        headers=headers_a,
        json={"provider": "INSTAGRAM", "display_name": "IG Biz", "bot_token": SAMPLE_BOT_TOKEN},
    )
    assert ig_res.status_code == 422
    wa_res = client.post(
        "/api/v1/channels/accounts",
        headers=headers_a,
        json={"provider": "WHATSAPP", "display_name": "WA Biz", "bot_token": SAMPLE_BOT_TOKEN},
    )
    assert wa_res.status_code == 422

    # 2. Org A connects a Telegram Bot account
    conn_res = client.post(
        "/api/v1/channels/accounts",
        headers=headers_a,
        json={
            "provider": "TELEGRAM",
            "display_name": "Alpha Sales Bot",
            "bot_token": SAMPLE_BOT_TOKEN,
        },
    )
    assert conn_res.status_code == 201, conn_res.text
    conn_body = conn_res.json()
    account_id = conn_body["account"]["id"]
    webhook_secret = conn_body["webhook_secret_once"]
    assert len(webhook_secret) >= 20
    # Plaintext bot_token must NEVER leak in API response
    assert SAMPLE_BOT_TOKEN not in conn_res.text

    # Verify token is encrypted at rest in DB and RLS blocks reads without org context
    with SessionLocal() as db:
        clear_db_tenant_context(db)
        assert db.scalar(text("SELECT count(*) FROM connected_accounts")) == 0
        assert db.scalar(text("SELECT count(*) FROM webhook_events")) == 0

        set_db_tenant_context(db, organization_id=uuid.UUID(org_a["active_organization_id"]))
        raw_enc = db.scalar(
            text("SELECT credentials_encrypted FROM connected_accounts WHERE id = :aid"),
            {"aid": account_id},
        )
        assert raw_enc is not None
        assert SAMPLE_BOT_TOKEN not in raw_enc

    # 3. Cross-tenant isolation: Org B cannot list, health-check, or disconnect Org A's channel
    assert client.get("/api/v1/channels/accounts", headers=headers_b).json() == []
    assert (
        client.post(f"/api/v1/channels/accounts/{account_id}/health", headers=headers_b).status_code == 404
    )
    assert (
        client.post(f"/api/v1/channels/accounts/{account_id}/disconnect", headers=headers_b).status_code
        == 404
    )

    # 4. Offline health check succeeds on encrypted config
    hc_res = client.post(f"/api/v1/channels/accounts/{account_id}/health", headers=headers_a)
    assert hc_res.status_code == 200
    assert hc_res.json()["healthy"] is True
    assert hc_res.json()["mode"] == "CONFIG_VALIDATED_OFFLINE"

    # 5. Adversarial webhook checks: missing secret, wrong secret, unknown account all fail with 401
    tg_update = {
        "update_id": 88442211,
        "message": {
            "message_id": 101,
            "date": 1730001000,
            "from": {"id": 777001, "first_name": "Omar", "last_name": "Saleh", "username": "omars"},
            "chat": {"id": 777001, "type": "private"},
            "text": "Can we negotiate 100 enterprise seats on annual billing?",
        },
    }
    assert client.post(f"/api/v1/webhooks/telegram/{account_id}", json=tg_update).status_code == 401
    assert (
        client.post(
            f"/api/v1/webhooks/telegram/{account_id}",
            headers={"X-Telegram-Bot-Api-Secret-Token": "forged-secret"},
            json=tg_update,
        ).status_code
        == 401
    )
    assert (
        client.post(
            f"/api/v1/webhooks/telegram/{uuid.uuid4()}",
            headers={"X-Telegram-Bot-Api-Secret-Token": webhook_secret},
            json=tg_update,
        ).status_code
        == 401
    )

    # 6. Valid Telegram webhook ingests customer, conversation, and inbound message under Org A's RLS
    wh_res = client.post(
        f"/api/v1/webhooks/telegram/{account_id}",
        headers={"X-Telegram-Bot-Api-Secret-Token": webhook_secret},
        json=tg_update,
    )
    assert wh_res.status_code == 200, wh_res.text
    wh_body = wh_res.json()
    assert wh_body["status"] == "processed"
    assert wh_body["duplicate"] is False
    conv_id = wh_body["conversation_id"]
    assert conv_id is not None

    # 7. Idempotency / Replay protection: exact same update_id is ignored with zero duplicates
    dup_res = client.post(
        f"/api/v1/webhooks/telegram/{account_id}",
        headers={"X-Telegram-Bot-Api-Secret-Token": webhook_secret},
        json=tg_update,
    )
    assert dup_res.status_code == 200
    assert dup_res.json()["status"] == "duplicate_ignored"
    assert dup_res.json()["duplicate"] is True

    # Org A sees exactly 1 conversation & 1 message; Org B sees 0
    detail_a = client.get(f"/api/v1/conversations/{conv_id}", headers=headers_a)
    assert detail_a.status_code == 200
    assert len(detail_a.json()["messages"]) == 1
    assert client.get(f"/api/v1/conversations/{conv_id}", headers=headers_b).status_code == 404

    # 8. Outbound reply through connected channel persists message transparently in OFFLINE_RECORDED mode
    out_res = client.post(
        f"/api/v1/channels/accounts/{account_id}/send",
        headers=headers_a,
        json={"conversation_id": conv_id, "content": "Thanks Omar! Preparing your 100-seat proposal."},
    )
    assert out_res.status_code == 200, out_res.text
    out_body = out_res.json()
    assert out_body["mode"] == "OFFLINE_RECORDED"
    assert out_body["delivery_status"] == "QUEUED"

    # 9. Persisted Analytics Verification (strictly real DB rows, zero fabricated metrics, strict RLS)
    an_a = client.get("/api/v1/analytics/overview?days=30", headers=headers_a)
    assert an_a.status_code == 200, an_a.text
    metrics_a = an_a.json()
    assert metrics_a["communication"]["total_conversations"] == 1
    assert metrics_a["communication"]["conversations_by_provider"]["TELEGRAM"] == 1
    assert metrics_a["communication"]["total_messages"] == 2
    assert metrics_a["communication"]["webhook_events_by_status"]["PROCESSED"] == 1
    assert metrics_a["crm_and_leads"]["total_customers"] == 1
    # Zero evaluations -> honest null, never fabricated
    assert metrics_a["negotiation"]["avg_final_utility"] is None
    assert metrics_a["ai_and_governance"]["approval_rate"] is None
    assert any(c["provider"] == "TELEGRAM" and c["status"] == "CONNECTED" for c in metrics_a["channels"])

    an_b = client.get("/api/v1/analytics/overview?days=30", headers=headers_b)
    assert an_b.status_code == 200
    metrics_b = an_b.json()
    assert metrics_b["communication"]["total_conversations"] == 0
    assert metrics_b["crm_and_leads"]["total_customers"] == 0
    assert metrics_b["channels"] == []

    # 10. Disconnect account -> previously valid webhook secret is immediately rejected with 401
    disc_res = client.post(f"/api/v1/channels/accounts/{account_id}/disconnect", headers=headers_a)
    assert disc_res.status_code == 200
    assert disc_res.json()["status"] == "DISCONNECTED"

    tg_update_next = {**tg_update, "update_id": 88442299}
    post_disc = client.post(
        f"/api/v1/webhooks/telegram/{account_id}",
        headers={"X-Telegram-Bot-Api-Secret-Token": webhook_secret},
        json=tg_update_next,
    )
    assert post_disc.status_code == 401
