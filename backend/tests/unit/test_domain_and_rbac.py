from decimal import Decimal
import uuid

import pytest

from app.core.errors import UnauthorizedError, ValidationDomainError
from app.core.rbac import Permission, Role, can_assign_role, has_permission
from app.core.security import (
    create_access_token,
    decode_token,
    decrypt_secret,
    encrypt_secret,
    hash_password,
    verify_password,
)
from app.domain.policies.models import AutonomyMode, PolicyInput, validate_organization_policy


def test_rbac_permission_matrix():
    assert has_permission(Role.OWNER, Permission.POLICY_UPDATE) is True
    assert has_permission(Role.OWNER, Permission.AUDIT_READ) is True
    assert has_permission(Role.VIEWER, Permission.ORG_READ) is True
    assert has_permission(Role.VIEWER, Permission.POLICY_UPDATE) is False
    assert has_permission(Role.VIEWER, Permission.MEMBER_INVITE) is False
    assert has_permission(Role.VIEWER, Permission.AUDIT_READ) is False
    assert has_permission(Role.SALES_AGENT, Permission.NEGOTIATION_EXECUTE) is True
    assert has_permission(Role.SUPPORT_AGENT, Permission.NEGOTIATION_EXECUTE) is False


def test_role_assignment_hierarchy():
    assert can_assign_role(Role.OWNER, Role.ADMIN) is True
    assert can_assign_role(Role.OWNER, Role.OWNER) is True
    assert can_assign_role(Role.ADMIN, Role.MANAGER) is True
    assert can_assign_role(Role.ADMIN, Role.OWNER) is False
    assert can_assign_role(Role.MANAGER, Role.SALES_AGENT) is True
    assert can_assign_role(Role.MANAGER, Role.ADMIN) is False
    assert can_assign_role(Role.VIEWER, Role.VIEWER) is False


def test_policy_domain_validation():
    # Valid policy passes
    validate_organization_policy(
        PolicyInput(
            autonomy_mode=AutonomyMode.SUPERVISED_AUTONOMY,
            max_discount_pct=Decimal("15.00"),
            min_margin_pct=Decimal("30.00"),
            require_human_approval_above_discount_pct=Decimal("8.00"),
            approved_tone="PROFESSIONAL",
            restricted_commitments=["no_unverified_refunds"],
        )
    )

    # Approval threshold above max discount fails
    with pytest.raises(ValidationDomainError):
        validate_organization_policy(
            PolicyInput(
                autonomy_mode=AutonomyMode.COPILOT,
                max_discount_pct=Decimal("10.00"),
                min_margin_pct=Decimal("25.00"),
                require_human_approval_above_discount_pct=Decimal("15.00"),
                approved_tone="PROFESSIONAL",
                restricted_commitments=[],
            )
        )

    # Controlled autonomy with >30% max discount fails
    with pytest.raises(ValidationDomainError):
        validate_organization_policy(
            PolicyInput(
                autonomy_mode=AutonomyMode.CONTROLLED_AUTONOMY,
                max_discount_pct=Decimal("40.00"),
                min_margin_pct=Decimal("20.00"),
                require_human_approval_above_discount_pct=Decimal("20.00"),
                approved_tone="PROFESSIONAL",
                restricted_commitments=[],
            )
        )


def test_argon2_hashing_jwt_and_fernet_encryption():
    hashed = hash_password("StrongPass123!")
    assert hashed != "StrongPass123!"
    assert verify_password("StrongPass123!", hashed) is True
    assert verify_password("WrongPass!", hashed) is False

    uid = uuid.uuid4()
    oid = uuid.uuid4()
    token = create_access_token(uid, oid)
    decoded = decode_token(token, expected_type="access")
    assert decoded["sub"] == str(uid)
    assert decoded["org_id"] == str(oid)

    with pytest.raises(UnauthorizedError):
        decode_token(token, expected_type="refresh")

    ciphertext = encrypt_secret("tg_bot_token_secret_123")
    assert "tg_bot_token_secret_123" not in ciphertext
    assert decrypt_secret(ciphertext) == "tg_bot_token_secret_123"
