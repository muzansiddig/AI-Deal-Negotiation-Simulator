from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.application.audit_service import record_audit_event
from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ValidationDomainError
from app.core.rbac import Role, can_assign_role
from app.core.security import generate_opaque_token, hash_opaque_token
from app.domain.policies.models import AutonomyMode, PolicyInput, validate_organization_policy
from app.infrastructure.db.models import (
    AuditLog,
    Invitation,
    Organization,
    OrganizationMembership,
    OrganizationPolicy,
    User,
)
from app.infrastructure.db.session import set_db_tenant_context


def get_organization_with_policy(db: Session, *, organization_id: UUID) -> tuple[Organization, OrganizationPolicy]:
    org = db.scalar(select(Organization).where(Organization.id == organization_id))
    if org is None:
        raise NotFoundError("Organization not found.")
    policy = db.scalar(select(OrganizationPolicy).where(OrganizationPolicy.organization_id == organization_id))
    if policy is None:
        policy = OrganizationPolicy(organization_id=organization_id)
        db.add(policy)
        db.flush()
        db.refresh(policy)
        db.commit()
    return org, policy


def update_organization_profile(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    name: str,
    ip_address: str | None = None,
) -> Organization:
    org = db.scalar(select(Organization).where(Organization.id == organization_id))
    if org is None:
        raise NotFoundError("Organization not found.")
    old_name = org.name
    org.name = name.strip()
    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="organization.updated",
        resource_type="organization",
        resource_id=str(organization_id),
        ip_address=ip_address,
        metadata={"old_name": old_name, "new_name": org.name},
    )
    db.flush()
    db.refresh(org)
    db.commit()
    return org


def update_organization_policy(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    autonomy_mode: AutonomyMode,
    max_discount_pct: Decimal,
    min_margin_pct: Decimal,
    require_human_approval_above_discount_pct: Decimal,
    approved_tone: str,
    restricted_commitments: list[str],
    escalation_rules: dict,
    ip_address: str | None = None,
) -> OrganizationPolicy:
    validate_organization_policy(
        PolicyInput(
            autonomy_mode=autonomy_mode,
            max_discount_pct=max_discount_pct,
            min_margin_pct=min_margin_pct,
            require_human_approval_above_discount_pct=require_human_approval_above_discount_pct,
            approved_tone=approved_tone,
            restricted_commitments=restricted_commitments,
        )
    )

    policy = db.scalar(select(OrganizationPolicy).where(OrganizationPolicy.organization_id == organization_id))
    if policy is None:
        policy = OrganizationPolicy(organization_id=organization_id)
        db.add(policy)

    policy.autonomy_mode = autonomy_mode.value
    policy.max_discount_pct = max_discount_pct
    policy.min_margin_pct = min_margin_pct
    policy.require_human_approval_above_discount_pct = require_human_approval_above_discount_pct
    policy.approved_tone = approved_tone.strip()
    policy.restricted_commitments_json = restricted_commitments
    policy.escalation_rules_json = escalation_rules

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="policy.updated",
        resource_type="organization_policy",
        resource_id=str(organization_id),
        ip_address=ip_address,
        metadata={
            "autonomy_mode": policy.autonomy_mode,
            "max_discount_pct": str(policy.max_discount_pct),
            "min_margin_pct": str(policy.min_margin_pct),
            "approval_threshold_pct": str(policy.require_human_approval_above_discount_pct),
        },
    )
    db.flush()
    db.refresh(policy)
    db.commit()
    return policy


def list_organization_members(db: Session, *, organization_id: UUID) -> list[tuple[OrganizationMembership, User]]:
    rows = db.execute(
        select(OrganizationMembership, User)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(OrganizationMembership.organization_id == organization_id)
        .order_by(OrganizationMembership.created_at.asc())
    ).all()
    return [(row[0], row[1]) for row in rows]


def update_member_role(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    actor_role: Role,
    membership_id: UUID,
    new_role: Role,
    ip_address: str | None = None,
) -> tuple[OrganizationMembership, User]:
    if not can_assign_role(actor_role, new_role):
        raise ForbiddenError(f"Role {actor_role.value} cannot assign role {new_role.value}.")

    row = db.execute(
        select(OrganizationMembership, User)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(
            OrganizationMembership.id == membership_id,
            OrganizationMembership.organization_id == organization_id,
        )
    ).first()
    if row is None:
        raise NotFoundError("Organization member not found.")

    membership, member_user = row[0], row[1]
    if membership.role == Role.OWNER.value and new_role != Role.OWNER:
        owner_count = db.scalar(
            select(func.count(OrganizationMembership.id)).where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.role == Role.OWNER.value,
            )
        )
        if (owner_count or 0) <= 1:
            raise ValidationDomainError("Cannot demote the sole organization OWNER.")

    previous_role = membership.role
    membership.role = new_role.value

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="member.role_updated",
        resource_type="organization_membership",
        resource_id=str(membership.id),
        ip_address=ip_address,
        metadata={"target_email": member_user.email, "previous_role": previous_role, "new_role": new_role.value},
    )
    db.flush()
    db.refresh(membership)
    db.commit()
    return membership, member_user


def create_invitation(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    actor_role: Role,
    email: str,
    role: Role,
    ip_address: str | None = None,
) -> tuple[Invitation, str]:
    if not can_assign_role(actor_role, role):
        raise ForbiddenError(f"Role {actor_role.value} cannot invite members as {role.value}.")

    normalized_email = email.strip().lower()

    # Check plan member limit
    org = db.scalar(select(Organization).where(Organization.id == organization_id))
    max_members = int((org.usage_limits_json or {}).get("max_members", 10)) if org else 10
    current_members = db.scalar(
        select(func.count(OrganizationMembership.id)).where(OrganizationMembership.organization_id == organization_id)
    )
    if (current_members or 0) >= max_members:
        raise ValidationDomainError(f"Organization member limit ({max_members}) reached for current plan.")

    # Check if already a member
    existing_member = db.scalar(
        select(OrganizationMembership.id)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(OrganizationMembership.organization_id == organization_id, User.email == normalized_email)
    )
    if existing_member is not None:
        raise ConflictError("This user is already a member of the organization.")

    # Token format "<org_id>.<random_secret>" lets acceptance bind RLS to org_id safely without bypassing RLS
    raw_token = f"{organization_id}.{generate_opaque_token(24)}"
    invitation = Invitation(
        organization_id=organization_id,
        email=normalized_email,
        role=role.value,
        token_hash=hash_opaque_token(raw_token),
        invited_by_user_id=actor_user_id,
        status="PENDING",
        expires_at=datetime.now(timezone.utc) + timedelta(days=7),
    )
    db.add(invitation)

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="member.invited",
        resource_type="invitation",
        resource_id=str(invitation.id),
        ip_address=ip_address,
        metadata={"invited_email": normalized_email, "role": role.value},
    )
    db.flush()
    db.refresh(invitation)
    db.commit()
    return invitation, raw_token


def list_invitations(db: Session, *, organization_id: UUID) -> list[Invitation]:
    return list(
        db.scalars(
            select(Invitation)
            .where(Invitation.organization_id == organization_id)
            .order_by(Invitation.created_at.desc())
        ).all()
    )


def accept_invitation(
    db: Session,
    *,
    user: User,
    raw_token: str,
    ip_address: str | None = None,
) -> tuple[Organization, OrganizationMembership]:
    parts = raw_token.split(".", 1)
    if len(parts) != 2:
        raise ValidationDomainError("Malformed invitation token.")
    try:
        org_id = UUID(parts[0])
    except ValueError as exc:
        raise ValidationDomainError("Malformed invitation token.") from exc

    # Bind RLS strictly to the target org from token prefix
    set_db_tenant_context(db, organization_id=org_id, user_id=user.id)

    invitation = db.scalar(
        select(Invitation).where(
            Invitation.organization_id == org_id,
            Invitation.token_hash == hash_opaque_token(raw_token),
        )
    )
    if invitation is None:
        raise NotFoundError("Invitation not found or invalid.")
    if invitation.status != "PENDING":
        raise ConflictError(f"Invitation is already {invitation.status}.")
    if invitation.expires_at < datetime.now(timezone.utc):
        invitation.status = "EXPIRED"
        db.commit()
        raise ValidationDomainError("Invitation has expired.")
    if invitation.email.lower() != user.email.lower():
        raise ForbiddenError("This invitation was issued for a different email address.")

    existing = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == org_id,
            OrganizationMembership.user_id == user.id,
        )
    )
    if existing is not None:
        raise ConflictError("You are already a member of this organization.")

    membership = OrganizationMembership(
        organization_id=org_id,
        user_id=user.id,
        role=invitation.role,
    )
    invitation.status = "ACCEPTED"
    invitation.accepted_at = datetime.now(timezone.utc)
    db.add(membership)

    record_audit_event(
        db,
        organization_id=org_id,
        actor_user_id=user.id,
        action="member.invitation_accepted",
        resource_type="organization_membership",
        resource_id=str(membership.id),
        ip_address=ip_address,
        metadata={"role": membership.role},
    )
    db.flush()
    db.refresh(membership)
    org = db.scalar(select(Organization).where(Organization.id == org_id))
    db.commit()
    if org is None:
        raise NotFoundError("Organization not found.")
    return org, membership


def list_audit_logs(
    db: Session,
    *,
    organization_id: UUID,
    action: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AuditLog], int]:
    base_query = select(AuditLog).where(AuditLog.organization_id == organization_id)
    count_query = select(func.count(AuditLog.id)).where(AuditLog.organization_id == organization_id)
    if action:
        base_query = base_query.where(AuditLog.action == action)
        count_query = count_query.where(AuditLog.action == action)

    total = db.scalar(count_query) or 0
    items = list(
        db.scalars(
            base_query.order_by(AuditLog.created_at.desc()).offset(offset).limit(limit)
        ).all()
    )
    return items, int(total)
