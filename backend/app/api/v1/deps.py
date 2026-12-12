from dataclasses import dataclass
from typing import Callable
from uuid import UUID

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ForbiddenError, UnauthorizedError
from app.core.logging import organization_id_ctx
from app.core.rbac import Permission, Role, has_permission
from app.core.security import decode_token
from app.infrastructure.db.models import OrganizationMembership, User
from app.infrastructure.db.session import get_db, set_db_tenant_context

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class TenantContext:
    user: User
    organization_id: UUID
    role: Role
    ip_address: str | None


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> tuple[User, UUID | None]:
    if credentials is None or not credentials.credentials:
        raise UnauthorizedError("Missing Bearer authentication token.")
    payload = decode_token(credentials.credentials, expected_type="access")
    user_id = UUID(payload["sub"])
    token_org_id = UUID(payload["org_id"]) if payload.get("org_id") else None

    user = db.scalar(select(User).where(User.id == user_id, User.is_active.is_(True)))
    if user is None:
        raise UnauthorizedError("Authenticated user not found or inactive.")
    return user, token_org_id


def get_tenant_context(
    request: Request,
    x_organization_id: str | None = Header(default=None, alias="X-Organization-Id"),
    auth_info: tuple[User, UUID | None] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TenantContext:
    user, token_org_id = auth_info

    target_org_id: UUID | None = token_org_id
    if x_organization_id:
        try:
            target_org_id = UUID(x_organization_id)
        except ValueError as exc:
            raise ForbiddenError("Invalid X-Organization-Id header.") from exc

    if target_org_id is None:
        raise ForbiddenError("Organization context is required.")

    # Step 1: Authorize membership under user-self RLS before elevating to tenant org RLS
    set_db_tenant_context(db, user_id=user.id)
    membership = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.organization_id == target_org_id,
        )
    )
    if membership is None:
        raise ForbiddenError("You do not have access to this organization.")

    # Step 2: Bind transaction-scoped PostgreSQL RLS to the verified organization
    set_db_tenant_context(db, organization_id=target_org_id, user_id=user.id)
    organization_id_ctx.set(str(target_org_id))

    ip = request.client.host if request.client else None
    return TenantContext(
        user=user,
        organization_id=target_org_id,
        role=Role(membership.role),
        ip_address=ip,
    )


def require_permission(permission: Permission) -> Callable[[TenantContext], TenantContext]:
    def _checker(ctx: TenantContext = Depends(get_tenant_context)) -> TenantContext:
        if not has_permission(ctx.role, permission):
            raise ForbiddenError(f"Missing required permission: {permission.value}")
        return ctx

    return _checker
