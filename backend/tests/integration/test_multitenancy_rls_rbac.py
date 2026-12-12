import uuid

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.infrastructure.db.session import SessionLocal, clear_db_tenant_context, set_db_tenant_context
from app.main import app

client = TestClient(app)


def _unique_email(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"


def _register(prefix: str, org_name: str) -> dict:
    email = _unique_email(prefix)
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "full_name": f"{prefix.title()} User",
            "organization_name": org_name,
        },
    )
    assert res.status_code == 201, res.text
    data = res.json()
    data["email"] = email
    return data


def test_health_endpoint_connects_to_postgres():
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"
    assert "X-Request-ID" in res.headers


def test_cross_tenant_isolation_api_and_database_rls():
    org_a = _register("owner-a", "Alpha Corp")
    org_b = _register("owner-b", "Beta Corp")

    org_a_id = org_a["active_organization_id"]
    org_b_id = org_b["active_organization_id"]
    headers_a = {"Authorization": f"Bearer {org_a['access_token']}", "X-Organization-Id": org_a_id}
    headers_b = {"Authorization": f"Bearer {org_b['access_token']}", "X-Organization-Id": org_b_id}

    # Org A updates its policy to distinctive values
    upd_a = client.put(
        "/api/v1/organizations/current/policy",
        headers=headers_a,
        json={
            "autonomy_mode": "SUPERVISED_AUTONOMY",
            "max_discount_pct": 18.5,
            "min_margin_pct": 32.0,
            "require_human_approval_above_discount_pct": 9.0,
            "approved_tone": "CONSULTATIVE",
            "restricted_commitments": ["no_custom_sla"],
            "escalation_rules": {"low_confidence_below": 0.7},
        },
    )
    assert upd_a.status_code == 200, upd_a.text

    # 1. API-level Cross-Tenant Attack: Org B tries to access Org A via forged X-Organization-Id
    forged_headers = {"Authorization": f"Bearer {org_b['access_token']}", "X-Organization-Id": org_a_id}
    assert client.get("/api/v1/organizations/current", headers=forged_headers).status_code == 403
    assert client.get("/api/v1/organizations/current/policy", headers=forged_headers).status_code == 403
    assert client.get("/api/v1/members", headers=forged_headers).status_code == 403
    assert client.get("/api/v1/audit/logs", headers=forged_headers).status_code == 403

    # 2. Database-level PostgreSQL RLS Proof (WITHOUT any WHERE organization_id clause!)
    with SessionLocal() as db:
        # Fail-closed when no tenant context is set -> 0 rows!
        clear_db_tenant_context(db)
        assert db.execute(text("SELECT COUNT(*) FROM organization_policies")).scalar_one() == 0
        assert db.execute(text("SELECT COUNT(*) FROM audit_logs")).scalar_one() == 0

        # Under Org A context -> ONLY Org A rows visible
        set_db_tenant_context(db, organization_id=uuid.UUID(org_a_id))
        a_policy_orgs = [str(r[0]) for r in db.execute(text("SELECT organization_id FROM organization_policies")).all()]
        assert a_policy_orgs == [org_a_id]
        a_audit_orgs = {str(r[0]) for r in db.execute(text("SELECT organization_id FROM audit_logs")).all()}
        assert a_audit_orgs == {org_a_id}

        # Under Org B context -> ONLY Org B rows visible (zero leak from Org A)
        set_db_tenant_context(db, organization_id=uuid.UUID(org_b_id))
        b_policy_orgs = [str(r[0]) for r in db.execute(text("SELECT organization_id FROM organization_policies")).all()]
        assert b_policy_orgs == [org_b_id]
        b_audit_orgs = {str(r[0]) for r in db.execute(text("SELECT organization_id FROM audit_logs")).all()}
        assert b_audit_orgs == {org_b_id}

    # Verify Org B still has default COPILOT policy via API
    pol_b = client.get("/api/v1/organizations/current/policy", headers=headers_b)
    assert pol_b.status_code == 200
    assert pol_b.json()["autonomy_mode"] == "COPILOT"


def test_rbac_invitations_role_upgrades_and_audit_logs():
    owner = _register("rbac-owner", "Gamma Holdings")
    org_id = owner["active_organization_id"]
    owner_headers = {"Authorization": f"Bearer {owner['access_token']}", "X-Organization-Id": org_id}

    # Register a second user who will be invited as VIEWER into Gamma Holdings
    invitee = _register("rbac-viewer", "Personal Workspace")
    invitee_email = invitee["email"]

    # Owner invites invitee as VIEWER
    inv_res = client.post(
        "/api/v1/members/invitations",
        headers=owner_headers,
        json={"email": invitee_email, "role": "VIEWER"},
    )
    assert inv_res.status_code == 201, inv_res.text
    inv_token = inv_res.json()["invitation_token"]
    assert inv_token

    # Invitee accepts invitation
    acc_res = client.post(
        "/api/v1/members/invitations/accept",
        headers={"Authorization": f"Bearer {invitee['access_token']}"},
        json={"token": inv_token},
    )
    assert acc_res.status_code == 200, acc_res.text
    assert acc_res.json()["id"] == org_id
    assert acc_res.json()["role"] == "VIEWER"

    # VIEWER switches active org header to Gamma Holdings
    viewer_headers = {"Authorization": f"Bearer {invitee['access_token']}", "X-Organization-Id": org_id}

    # VIEWER can read org & policy
    assert client.get("/api/v1/organizations/current", headers=viewer_headers).status_code == 200
    assert client.get("/api/v1/organizations/current/policy", headers=viewer_headers).status_code == 200

    # VIEWER CANNOT mutate policy, invite members, or read audit logs
    assert (
        client.put(
            "/api/v1/organizations/current/policy",
            headers=viewer_headers,
            json={
                "autonomy_mode": "COPILOT",
                "max_discount_pct": 12,
                "min_margin_pct": 25,
                "require_human_approval_above_discount_pct": 5,
                "approved_tone": "PROFESSIONAL",
                "restricted_commitments": [],
                "escalation_rules": {},
            },
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/members/invitations",
            headers=viewer_headers,
            json={"email": _unique_email("blocked"), "role": "VIEWER"},
        ).status_code
        == 403
    )
    assert client.get("/api/v1/audit/logs", headers=viewer_headers).status_code == 403

    # Owner promotes VIEWER -> ADMIN
    members = client.get("/api/v1/members", headers=owner_headers).json()
    viewer_membership = next(m for m in members if m["email"] == invitee_email)
    promo = client.patch(
        f"/api/v1/members/{viewer_membership['membership_id']}/role",
        headers=owner_headers,
        json={"role": "ADMIN"},
    )
    assert promo.status_code == 200
    assert promo.json()["role"] == "ADMIN"

    # Now promoted ADMIN CAN update policy & read audit logs, but CANNOT assign OWNER
    assert (
        client.put(
            "/api/v1/organizations/current/policy",
            headers=viewer_headers,
            json={
                "autonomy_mode": "SUPERVISED_AUTONOMY",
                "max_discount_pct": 14,
                "min_margin_pct": 28,
                "require_human_approval_above_discount_pct": 6,
                "approved_tone": "EXECUTIVE",
                "restricted_commitments": ["no_verbal_discounts"],
                "escalation_rules": {},
            },
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/members/invitations",
            headers=viewer_headers,
            json={"email": _unique_email("illegal-owner"), "role": "OWNER"},
        ).status_code
        == 403
    )

    # Audit log contains persisted trail with request_ids
    logs_res = client.get("/api/v1/audit/logs", headers=viewer_headers)
    assert logs_res.status_code == 200
    actions = {item["action"] for item in logs_res.json()["items"]}
    assert "organization.registered" in actions
    assert "member.invited" in actions
    assert "member.invitation_accepted" in actions
    assert "member.role_updated" in actions
    assert "policy.updated" in actions
    assert all(item["request_id"] for item in logs_res.json()["items"])
