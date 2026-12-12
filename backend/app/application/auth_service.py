from datetime import datetime, timedelta, timezone
import re
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.audit_service import record_audit_event
from app.core.config import get_settings
from app.core.errors import ConflictError, UnauthorizedError
from app.core.rbac import Role
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_opaque_token,
    hash_password,
    verify_password,
)
from app.domain.policies.models import AutonomyMode, DEFAULT_PLAN_LIMITS, PlanTier
from app.infrastructure.db.models import (
    Organization,
    OrganizationMembership,
    OrganizationPolicy,
    RefreshToken,
    User,
)
from app.infrastructure.db.session import set_db_tenant_context


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug[:90] or "org"


def _unique_slug(db: Session, base_name: str) -> str:
    base = _slugify(base_name)
    candidate = base
    suffix = 1
    while db.scalar(select(Organization.id).where(Organization.slug == candidate)) is not None:
        suffix += 1
        candidate = f"{base}-{suffix}"
    return candidate


def _store_refresh_token(
    db: Session, *, user_id: UUID, raw_refresh_token: str, ip_address: str | None = None
) -> str:
    token_hash = hash_opaque_token(raw_refresh_token)
    expires_at = datetime.now(timezone.utc) + timedelta(days=get_settings().refresh_token_ttl_days)
    db.add(
        RefreshToken(
            user_id=user_id,
            token_hash=token_hash,
            expires_at=expires_at,
            ip_address=ip_address,
        )
    )
    return token_hash


def register_company_and_owner(
    db: Session,
    *,
    email: str,
    password: str,
    full_name: str,
    organization_name: str,
    ip_address: str | None = None,
) -> tuple[User, Organization, OrganizationMembership, str, str]:
    normalized_email = email.strip().lower()
    existing = db.scalar(select(User).where(User.email == normalized_email))
    if existing is not None:
        raise ConflictError("An account with this email already exists.")

    user = User(
        email=normalized_email,
        password_hash=hash_password(password),
        full_name=full_name.strip(),
        is_active=True,
    )
    org = Organization(
        name=organization_name.strip(),
        slug=_unique_slug(db, organization_name),
        plan_tier=PlanTier.FREE_TRIAL.value,
        usage_limits_json=DEFAULT_PLAN_LIMITS[PlanTier.FREE_TRIAL],
    )
    db.add_all([user, org])
    db.flush()

    set_db_tenant_context(db, organization_id=org.id, user_id=user.id)

    membership = OrganizationMembership(
        organization_id=org.id,
        user_id=user.id,
        role=Role.OWNER.value,
    )
    policy = OrganizationPolicy(
        organization_id=org.id,
        autonomy_mode=AutonomyMode.COPILOT.value,
    )
    db.add_all([membership, policy])

    record_audit_event(
        db,
        organization_id=org.id,
        actor_user_id=user.id,
        action="organization.registered",
        resource_type="organization",
        resource_id=str(org.id),
        ip_address=ip_address,
        metadata={"owner_email": normalized_email, "plan_tier": org.plan_tier},
    )

    access_token = create_access_token(user.id, org.id)
    refresh_token = create_refresh_token(user.id)
    _store_refresh_token(db, user_id=user.id, raw_refresh_token=refresh_token, ip_address=ip_address)

    db.flush()
    db.refresh(user)
    db.refresh(org)
    db.refresh(membership)
    db.commit()
    return user, org, membership, access_token, refresh_token


def authenticate_user(
    db: Session,
    *,
    email: str,
    password: str,
    ip_address: str | None = None,
) -> tuple[User, list[tuple[Organization, OrganizationMembership]], str, str]:
    normalized_email = email.strip().lower()
    user = db.scalar(select(User).where(User.email == normalized_email))
    if user is None or not user.is_active or not verify_password(password, user.password_hash):
        raise UnauthorizedError("Invalid email or password.")

    set_db_tenant_context(db, user_id=user.id)
    rows = db.execute(
        select(Organization, OrganizationMembership)
        .join(OrganizationMembership, OrganizationMembership.organization_id == Organization.id)
        .where(OrganizationMembership.user_id == user.id, Organization.is_active.is_(True))
        .order_by(OrganizationMembership.created_at.asc())
    ).all()

    memberships = [(row[0], row[1]) for row in rows]
    default_org_id = memberships[0][0].id if memberships else None

    if default_org_id is not None:
        set_db_tenant_context(db, organization_id=default_org_id, user_id=user.id)
        record_audit_event(
            db,
            organization_id=default_org_id,
            actor_user_id=user.id,
            action="auth.login",
            resource_type="user",
            resource_id=str(user.id),
            ip_address=ip_address,
        )

    access_token = create_access_token(user.id, default_org_id)
    refresh_token = create_refresh_token(user.id)
    _store_refresh_token(db, user_id=user.id, raw_refresh_token=refresh_token, ip_address=ip_address)
    db.commit()
    return user, memberships, access_token, refresh_token


def refresh_access_token(
    db: Session, *, refresh_token: str, ip_address: str | None = None
) -> tuple[str, str]:
    payload = decode_token(refresh_token, expected_type="refresh")
    user_id = UUID(payload["sub"])
    user = db.scalar(select(User).where(User.id == user_id, User.is_active.is_(True)))
    if user is None:
        raise UnauthorizedError("User account is inactive or no longer exists.")

    now = datetime.now(timezone.utc)
    token_hash = hash_opaque_token(refresh_token)
    stored = db.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == token_hash, RefreshToken.user_id == user.id)
        .with_for_update()
    )
    if stored is None or stored.revoked_at is not None or stored.expires_at < now:
        raise UnauthorizedError("Refresh token has been revoked or expired.")

    set_db_tenant_context(db, user_id=user.id)
    first_membership = db.scalar(
        select(OrganizationMembership)
        .where(OrganizationMembership.user_id == user.id)
        .order_by(OrganizationMembership.created_at.asc())
    )
    org_id = first_membership.organization_id if first_membership else None

    new_access = create_access_token(user.id, org_id)
    new_refresh = create_refresh_token(user.id)
    new_hash = _store_refresh_token(
        db, user_id=user.id, raw_refresh_token=new_refresh, ip_address=ip_address
    )
    stored.revoked_at = now
    stored.replaced_by_hash = new_hash
    db.commit()
    return new_access, new_refresh


def revoke_refresh_token(
    db: Session, *, user_id: UUID, refresh_token: str | None = None
) -> int:
    now = datetime.now(timezone.utc)
    q = select(RefreshToken).where(
        RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None)
    )
    if refresh_token:
        q = q.where(RefreshToken.token_hash == hash_opaque_token(refresh_token))
    tokens = list(db.scalars(q).all())
    for tok in tokens:
        tok.revoked_at = now
    db.commit()
    return len(tokens)


def list_user_organizations(
    db: Session, *, user_id: UUID
) -> list[tuple[Organization, OrganizationMembership]]:
    set_db_tenant_context(db, user_id=user_id)
    rows = db.execute(
        select(Organization, OrganizationMembership)
        .join(OrganizationMembership, OrganizationMembership.organization_id == Organization.id)
        .where(OrganizationMembership.user_id == user_id, Organization.is_active.is_(True))
        .order_by(OrganizationMembership.created_at.asc())
    ).all()
    return [(row[0], row[1]) for row in rows]
