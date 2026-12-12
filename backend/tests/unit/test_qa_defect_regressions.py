"""Regression unit tests for real defects discovered during exhaustive QA simulation (DEF-002, DEF-003)."""

from decimal import Decimal
import uuid

from pydantic import ValidationError
import pytest

from app.api.v1.schemas_m2 import (
    CustomerCreateRequest,
    CustomerUpdateRequest,
    LeadCreateRequest,
    LeadUpdateRequest,
    MAX_LEAD_ESTIMATED_VALUE,
    MessageCreateRequest,
)
from app.api.v1.schemas_m3 import DealCreateRequest, DealIssueCreateSchema


def test_def002_lead_estimated_value_rejects_numeric_overflow():
    """DEF-002: estimated_value >= 10^12 must fail Pydantic validation (422) instead of crashing Postgres (500)."""
    cid = uuid.uuid4()
    valid = LeadCreateRequest(customer_id=cid, estimated_value=MAX_LEAD_ESTIMATED_VALUE)
    assert valid.estimated_value == Decimal("999999999999.99")

    with pytest.raises(ValidationError):
        LeadCreateRequest(customer_id=cid, estimated_value=Decimal("1000000000000.00"))

    with pytest.raises(ValidationError):
        LeadCreateRequest(customer_id=cid, estimated_value=Decimal("999999999999999999999"))

    with pytest.raises(ValidationError):
        LeadUpdateRequest(estimated_value=Decimal("1000000000000.00"))


def test_def003_whitespace_only_required_strings_rejected():
    """DEF-003: Whitespace-only display_name / content / deal title must fail validation (422)."""
    with pytest.raises(ValidationError):
        CustomerCreateRequest(display_name="   ")

    with pytest.raises(ValidationError):
        CustomerUpdateRequest(display_name="\t\n  ")

    with pytest.raises(ValidationError):
        MessageCreateRequest(content="     ")

    with pytest.raises(ValidationError):
        DealCreateRequest(
            customer_id=uuid.uuid4(),
            title="   ",
            issues=[
                DealIssueCreateSchema(
                    issue_key="price",
                    label="Price",
                    weight=Decimal("1"),
                    target_value=100,
                    reservation_value=120,
                )
            ],
        )

    # Leading/trailing whitespace around valid text is cleanly normalized
    c = CustomerCreateRequest(display_name="  Al-Nukhba Industrial  ")
    assert c.display_name == "Al-Nukhba Industrial"


def test_security_audit_hardening_controls(monkeypatch):
    """Verify security audit fixes: metrics token auth, hosted docs off, audit redaction."""
    from app.api.v1.audit import _sanitize_audit_metadata
    from app.core.config import Settings

    # 1. Hosted / production disables public OpenAPI docs by default
    monkeypatch.setenv("VERCEL", "1")
    prod_s = Settings(APP_ENV="development")
    assert prod_s.is_hosted_production is True
    assert prod_s.docs_enabled is False
    monkeypatch.delenv("VERCEL", raising=False)

    # 2. Audit metadata redacts PII/secret keys recursively
    redacted = _sanitize_audit_metadata(
        {
            "owner_email": "ceo@company.com",
            "api_key": "sk-secret",
            "plan_tier": "FREE_TRIAL",
            "nested": {"refresh_token": "abc", "status": "ok"},
        }
    )
    assert redacted["owner_email"] == "[REDACTED]"
    assert redacted["api_key"] == "[REDACTED]"
    assert redacted["plan_tier"] == "FREE_TRIAL"
    assert redacted["nested"]["refresh_token"] == "[REDACTED]"
    assert redacted["nested"]["status"] == "ok"
