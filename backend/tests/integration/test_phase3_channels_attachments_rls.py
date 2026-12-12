"""Phase 3 live PostgreSQL 16 integration, adversarial webhook, RLS, attachment ingestion,
and outbox worker cycle tests."""

from __future__ import annotations

import io
import json
import uuid

from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import text

from app.application.outbox_worker import enqueue_background_job
from app.infrastructure.db.session import SessionLocal, clear_db_tenant_context, set_db_tenant_context
from app.infrastructure.integrations.whatsapp import compute_whatsapp_signature
from app.main import app
from app.worker_main import run_worker_cycle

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


def _sample_xlsx_bytes() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Quote"
    ws.append(["Product", "Quantity", "Unit Price", "Total Price", "Payment Terms"])
    ws.append(["Hydraulic Valves", "50 units", "USD 80.00", "USD 4000.00", "NET-30"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_phase3_whatsapp_email_webhooks_attachments_rls_and_outbox_worker():
    org_a, headers_a = _register_org("p3-a", "Phase3 Alpha")
    org_b, headers_b = _register_org("p3-b", "Phase3 Beta")
    org_a_id = uuid.UUID(org_a["active_organization_id"])

    # 1. Connect WhatsApp Cloud API account (credentials encrypted at rest, never leaked)
    wa_creds = {
        "phone_number_id": "106540352242922",
        "access_token": "EAAGm0PX4ZCpsBA-phase3-permanent-token-9876543210",
        "app_secret": "phase3-meta-app-secret-0123456789",
        "verify_token": "phase3-verify-token-99",
    }
    wa_conn = client.post(
        "/api/v1/channels/accounts",
        headers=headers_a,
        json={"provider": "WHATSAPP", "display_name": "Alpha WhatsApp", "credentials": wa_creds},
    )
    assert wa_conn.status_code == 201, wa_conn.text
    wa_account_id = wa_conn.json()["account"]["id"]
    assert wa_creds["access_token"] not in wa_conn.text
    assert wa_creds["app_secret"] not in wa_conn.text

    # Meta GET hub challenge handshake
    ok_challenge = client.get(
        f"/api/v1/webhooks/whatsapp/{wa_account_id}",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": wa_creds["verify_token"],
            "hub.challenge": "CHALLENGE_OK_99",
        },
    )
    assert ok_challenge.status_code == 200
    assert ok_challenge.text == "CHALLENGE_OK_99"

    bad_challenge = client.get(
        f"/api/v1/webhooks/whatsapp/{wa_account_id}",
        params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "X"},
    )
    assert bad_challenge.status_code == 401

    # WhatsApp POST webhook adversarial HMAC tests
    wa_payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "109876543210987",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "contacts": [{"profile": {"name": "Nasser Supplier"}, "wa_id": "966559998877"}],
                            "messages": [
                                {
                                    "from": "966559998877",
                                    "id": f"wamid.{uuid.uuid4().hex}",
                                    "timestamp": "1734002000",
                                    "type": "text",
                                    "text": {"body": "Product: Valves, quantity: 50 units, unit price: USD 85.00"},
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }
    raw_wa = json.dumps(wa_payload).encode("utf-8")
    valid_sig = compute_whatsapp_signature(wa_creds["app_secret"], raw_wa)

    # Missing & forged signatures fail with 401
    assert client.post(f"/api/v1/webhooks/whatsapp/{wa_account_id}", content=raw_wa).status_code == 401
    assert (
        client.post(
            f"/api/v1/webhooks/whatsapp/{wa_account_id}",
            content=raw_wa,
            headers={"X-Hub-Signature-256": "sha256=deadbeef"},
        ).status_code
        == 401
    )

    # Valid HMAC ingests message under Org A RLS; replay is idempotent
    wa_in = client.post(
        f"/api/v1/webhooks/whatsapp/{wa_account_id}",
        content=raw_wa,
        headers={"X-Hub-Signature-256": valid_sig, "Content-Type": "application/json"},
    )
    assert wa_in.status_code == 200, wa_in.text
    assert wa_in.json()["status"] == "processed"
    wa_conv_id = wa_in.json()["conversation_id"]

    wa_dup = client.post(
        f"/api/v1/webhooks/whatsapp/{wa_account_id}",
        content=raw_wa,
        headers={"X-Hub-Signature-256": valid_sig, "Content-Type": "application/json"},
    )
    assert wa_dup.status_code == 200
    assert wa_dup.json()["duplicate"] is True

    # Org B cannot access Org A's WhatsApp conversation
    assert client.get(f"/api/v1/conversations/{wa_conv_id}", headers=headers_b).status_code == 404

    # 2. Connect Email channel + test RFC-5322 conversation threading & Message-ID idempotency
    email_creds = {
        "email_address": "buyer@alpha-corp.example",
        "imap_host": "imap.alpha-corp.example",
        "smtp_host": "smtp.alpha-corp.example",
        "username": "buyer@alpha-corp.example",
        "password": "secret-app-password-123",
    }
    em_conn = client.post(
        "/api/v1/channels/accounts",
        headers=headers_a,
        json={"provider": "EMAIL", "display_name": "Alpha Procurement Inbox", "credentials": email_creds},
    )
    assert em_conn.status_code == 201, em_conn.text
    em_account_id = em_conn.json()["account"]["id"]
    em_secret = em_conn.json()["webhook_secret_once"]
    assert email_creds["password"] not in em_conn.text

    msg1_id = f"<offer-1-{uuid.uuid4().hex[:8]}@supplier.example>"
    msg2_id = f"<offer-2-{uuid.uuid4().hex[:8]}@supplier.example>"

    # Missing / wrong webhook secret rejected
    assert (
        client.post(
            f"/api/v1/webhooks/email/{em_account_id}",
            json={"message_id": msg1_id, "from": "quotes@supplier.example", "subject": "Valves RFQ", "text": "Quote 1"},
        ).status_code
        == 401
    )

    em1 = client.post(
        f"/api/v1/webhooks/email/{em_account_id}",
        headers={"X-Webhook-Secret": em_secret},
        json={
            "message_id": msg1_id,
            "from": "Salma Supplier <quotes@supplier.example>",
            "subject": "Valves RFQ",
            "text": "Product: Hydraulic Valves, quantity: 50 units, unit price: USD 90.00.",
        },
    )
    assert em1.status_code == 200, em1.text
    em_conv_id = em1.json()["conversation_id"]

    # Reply referencing msg1_id MUST thread into the exact same conversation
    em2 = client.post(
        f"/api/v1/webhooks/email/{em_account_id}",
        headers={"X-Webhook-Secret": em_secret},
        json={
            "message_id": msg2_id,
            "in_reply_to": msg1_id,
            "references": [msg1_id],
            "from": "Salma Supplier <quotes@supplier.example>",
            "subject": "Re: Valves RFQ",
            "text": "Revised offer: unit price: USD 82.00, payment terms NET-30 instead.",
        },
    )
    assert em2.status_code == 200, em2.text
    assert em2.json()["conversation_id"] == em_conv_id

    # Replay msg1_id is ignored
    em1_dup = client.post(
        f"/api/v1/webhooks/email/{em_account_id}",
        headers={"X-Webhook-Secret": em_secret},
        json={
            "message_id": msg1_id,
            "from": "Salma Supplier <quotes@supplier.example>",
            "subject": "Valves RFQ",
            "text": "Duplicate delivery",
        },
    )
    assert em1_dup.status_code == 200
    assert em1_dup.json()["duplicate"] is True

    # 3. Upload XLSX attachment -> verify page/cell evidence & fail-closed RLS on offer_attachments
    att_res = client.post(
        f"/api/v1/conversations/{em_conv_id}/attachments/ingest",
        headers=headers_a,
        files={
            "file": (
                "supplier_pricing.xlsx",
                _sample_xlsx_bytes(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        data={"expected_currency": "USD"},
    )
    assert att_res.status_code == 201, att_res.text
    att_body = att_res.json()
    assert att_body["extraction"]["unit_price"]["value"] == "80.00"
    assert att_body["extraction"]["unit_price"]["source_message_id"] == "supplier_pricing.xlsx#Quote!A2:E2"
    assert att_body["extraction"]["deterministic_totals_valid"] is True

    # Org A can list attachments; Org B gets 404; DB RLS returns 0 rows without org context
    assert len(client.get(f"/api/v1/conversations/{em_conv_id}/attachments", headers=headers_a).json()) == 1
    assert client.get(f"/api/v1/conversations/{em_conv_id}/attachments", headers=headers_b).status_code == 404

    with SessionLocal() as db:
        clear_db_tenant_context(db)
        assert db.scalar(text("SELECT count(*) FROM offer_attachments")) == 0
        set_db_tenant_context(db, organization_id=org_a_id)
        assert db.scalar(text("SELECT count(*) FROM offer_attachments")) >= 1

        # 4. Enqueue an outbox background job and prove worker_main runs it under strict RLS
        enqueue_background_job(
            db,
            organization_id=org_a_id,
            job_type="noop.health_ping",
            payload={"source": "phase3_test"},
        )
        db.commit()

    cycle = run_worker_cycle(heartbeat_path=None)
    assert cycle["orgs_scanned"] >= 1
    assert cycle["SUCCEEDED"] >= 1
