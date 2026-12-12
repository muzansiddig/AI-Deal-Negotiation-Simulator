from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.api.v1.deps import TenantContext, get_current_user, require_permission
from app.api.v1.schemas import (
    AcceptInvitationRequest,
    CreateInvitationRequest,
    InvitationResponse,
    MemberResponse,
    OrganizationSummary,
    UpdateMemberRoleRequest,
)
from app.application import organization_service
from app.core.rbac import Permission, Role
from app.infrastructure.db.models import User
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/members", tags=["members"])


@router.get("", response_model=list[MemberResponse])
def list_members(
    ctx: TenantContext = Depends(require_permission(Permission.MEMBER_READ)),
    db: Session = Depends(get_db),
) -> list[MemberResponse]:
    rows = organization_service.list_organization_members(db, organization_id=ctx.organization_id)
    return [
        MemberResponse(
            membership_id=m.id,
            user_id=u.id,
            email=u.email,
            full_name=u.full_name,
            role=Role(m.role),
            joined_at=m.created_at,
        )
        for m, u in rows
    ]


@router.patch("/{membership_id}/role", response_model=MemberResponse)
def change_member_role(
    membership_id: UUID,
    payload: UpdateMemberRoleRequest,
    ctx: TenantContext = Depends(require_permission(Permission.MEMBER_MANAGE)),
    db: Session = Depends(get_db),
) -> MemberResponse:
    m, u = organization_service.update_member_role(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        actor_role=ctx.role,
        membership_id=membership_id,
        new_role=payload.role,
        ip_address=ctx.ip_address,
    )
    return MemberResponse(
        membership_id=m.id,
        user_id=u.id,
        email=u.email,
        full_name=u.full_name,
        role=Role(m.role),
        joined_at=m.created_at,
    )


@router.get("/invitations", response_model=list[InvitationResponse])
def get_invitations(
    ctx: TenantContext = Depends(require_permission(Permission.MEMBER_READ)),
    db: Session = Depends(get_db),
) -> list[InvitationResponse]:
    items = organization_service.list_invitations(db, organization_id=ctx.organization_id)
    return [
        InvitationResponse(
            id=inv.id,
            organization_id=inv.organization_id,
            email=inv.email,
            role=Role(inv.role),
            status=inv.status,
            expires_at=inv.expires_at,
            accepted_at=inv.accepted_at,
            created_at=inv.created_at,
        )
        for inv in items
    ]


@router.post("/invitations", response_model=InvitationResponse, status_code=status.HTTP_201_CREATED)
def invite_member(
    payload: CreateInvitationRequest,
    ctx: TenantContext = Depends(require_permission(Permission.MEMBER_INVITE)),
    db: Session = Depends(get_db),
) -> InvitationResponse:
    inv, raw_token = organization_service.create_invitation(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        actor_role=ctx.role,
        email=payload.email,
        role=payload.role,
        ip_address=ctx.ip_address,
    )
    return InvitationResponse(
        id=inv.id,
        organization_id=inv.organization_id,
        email=inv.email,
        role=Role(inv.role),
        status=inv.status,
        expires_at=inv.expires_at,
        accepted_at=inv.accepted_at,
        created_at=inv.created_at,
        invitation_token=raw_token,
    )


@router.post("/invitations/accept", response_model=OrganizationSummary)
def accept_invite(
    payload: AcceptInvitationRequest,
    request: Request,
    auth_info: tuple[User, object] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrganizationSummary:
    user, _ = auth_info
    ip = request.client.host if request.client else None
    org, membership = organization_service.accept_invitation(
        db, user=user, raw_token=payload.token, ip_address=ip
    )
    return OrganizationSummary(
        id=org.id,
        name=org.name,
        slug=org.slug,
        plan_tier=org.plan_tier,
        role=Role(membership.role),
        usage_limits=org.usage_limits_json or {},
        created_at=org.created_at,
    )
