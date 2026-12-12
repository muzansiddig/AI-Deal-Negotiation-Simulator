from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.deps import TenantContext, require_permission
from app.api.v1.schemas import (
    OrganizationDetailResponse,
    OrganizationPolicyResponse,
    OrganizationPolicyUpdateRequest,
    OrganizationSummary,
    OrganizationUpdateRequest,
)
from app.application import organization_service
from app.core.rbac import Permission, ROLE_PERMISSIONS
from app.domain.policies.models import AutonomyMode
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/organizations", tags=["organizations"])


def _to_policy_response(policy) -> OrganizationPolicyResponse:
    return OrganizationPolicyResponse(
        organization_id=policy.organization_id,
        autonomy_mode=AutonomyMode(policy.autonomy_mode),
        max_discount_pct=policy.max_discount_pct,
        min_margin_pct=policy.min_margin_pct,
        require_human_approval_above_discount_pct=policy.require_human_approval_above_discount_pct,
        approved_tone=policy.approved_tone,
        restricted_commitments=policy.restricted_commitments_json or [],
        escalation_rules=policy.escalation_rules_json or {},
        updated_at=policy.updated_at,
    )


@router.get("/current", response_model=OrganizationDetailResponse)
def get_current_organization(
    ctx: TenantContext = Depends(require_permission(Permission.ORG_READ)),
    db: Session = Depends(get_db),
) -> OrganizationDetailResponse:
    org, policy = organization_service.get_organization_with_policy(db, organization_id=ctx.organization_id)
    return OrganizationDetailResponse(
        organization=OrganizationSummary(
            id=org.id,
            name=org.name,
            slug=org.slug,
            plan_tier=org.plan_tier,
            role=ctx.role,
            usage_limits=org.usage_limits_json or {},
            created_at=org.created_at,
        ),
        policy=_to_policy_response(policy),
        permissions=sorted(p.value for p in ROLE_PERMISSIONS[ctx.role]),
    )


@router.patch("/current", response_model=OrganizationSummary)
def update_current_organization(
    payload: OrganizationUpdateRequest,
    ctx: TenantContext = Depends(require_permission(Permission.ORG_UPDATE)),
    db: Session = Depends(get_db),
) -> OrganizationSummary:
    org = organization_service.update_organization_profile(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        name=payload.name,
        ip_address=ctx.ip_address,
    )
    return OrganizationSummary(
        id=org.id,
        name=org.name,
        slug=org.slug,
        plan_tier=org.plan_tier,
        role=ctx.role,
        usage_limits=org.usage_limits_json or {},
        created_at=org.created_at,
    )


@router.get("/current/policy", response_model=OrganizationPolicyResponse)
def get_policy(
    ctx: TenantContext = Depends(require_permission(Permission.POLICY_READ)),
    db: Session = Depends(get_db),
) -> OrganizationPolicyResponse:
    _, policy = organization_service.get_organization_with_policy(db, organization_id=ctx.organization_id)
    return _to_policy_response(policy)


@router.put("/current/policy", response_model=OrganizationPolicyResponse)
def update_policy(
    payload: OrganizationPolicyUpdateRequest,
    ctx: TenantContext = Depends(require_permission(Permission.POLICY_UPDATE)),
    db: Session = Depends(get_db),
) -> OrganizationPolicyResponse:
    policy = organization_service.update_organization_policy(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        autonomy_mode=payload.autonomy_mode,
        max_discount_pct=payload.max_discount_pct,
        min_margin_pct=payload.min_margin_pct,
        require_human_approval_above_discount_pct=payload.require_human_approval_above_discount_pct,
        approved_tone=payload.approved_tone,
        restricted_commitments=payload.restricted_commitments,
        escalation_rules=payload.escalation_rules,
        ip_address=ctx.ip_address,
    )
    return _to_policy_response(policy)
