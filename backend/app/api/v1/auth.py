from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.api.v1.deps import get_current_user
from app.api.v1.schemas import (
    AuthResponse,
    LoginRequest,
    OrganizationSummary,
    RefreshRequest,
    RegisterRequest,
    TokenPairResponse,
    UserSummary,
)
from app.application import auth_service
from app.core.rbac import Role
from app.infrastructure.db.models import User
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/auth", tags=["auth"])


def _org_summary(org, membership) -> OrganizationSummary:
    return OrganizationSummary(
        id=org.id,
        name=org.name,
        slug=org.slug,
        plan_tier=org.plan_tier,
        role=Role(membership.role),
        usage_limits=org.usage_limits_json or {},
        created_at=org.created_at,
    )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)) -> AuthResponse:
    ip = request.client.host if request.client else None
    user, org, membership, access_token, refresh_token = auth_service.register_company_and_owner(
        db,
        email=payload.email,
        password=payload.password,
        full_name=payload.full_name,
        organization_name=payload.organization_name,
        ip_address=ip,
    )
    return AuthResponse(
        user=UserSummary.model_validate(user),
        organizations=[_org_summary(org, membership)],
        active_organization_id=org.id,
        access_token=access_token,
        refresh_token=refresh_token,
    )


@router.post("/login", response_model=AuthResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)) -> AuthResponse:
    ip = request.client.host if request.client else None
    user, memberships, access_token, refresh_token = auth_service.authenticate_user(
        db, email=payload.email, password=payload.password, ip_address=ip
    )
    orgs = [_org_summary(o, m) for o, m in memberships]
    return AuthResponse(
        user=UserSummary.model_validate(user),
        organizations=orgs,
        active_organization_id=orgs[0].id if orgs else None,
        access_token=access_token,
        refresh_token=refresh_token,
    )


@router.post("/refresh", response_model=TokenPairResponse)
def refresh(payload: RefreshRequest, request: Request, db: Session = Depends(get_db)) -> TokenPairResponse:
    ip = request.client.host if request.client else None
    access_token, refresh_token = auth_service.refresh_access_token(
        db, refresh_token=payload.refresh_token, ip_address=ip
    )
    return TokenPairResponse(access_token=access_token, refresh_token=refresh_token)


@router.post("/logout", response_model=dict)
def logout(
    payload: RefreshRequest | None = None,
    auth_info: tuple[User, object] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    user, _ = auth_info
    revoked = auth_service.revoke_refresh_token(
        db,
        user_id=user.id,
        refresh_token=payload.refresh_token if payload else None,
    )
    return {"status": "logged_out", "revoked_sessions": revoked}


@router.get("/me", response_model=dict)
def me(
    auth_info: tuple[User, object] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    user, token_org_id = auth_info
    memberships = auth_service.list_user_organizations(db, user_id=user.id)
    orgs = [_org_summary(o, m).model_dump(mode="json") for o, m in memberships]
    return {
        "user": UserSummary.model_validate(user).model_dump(mode="json"),
        "organizations": orgs,
        "active_organization_id": str(token_org_id) if token_org_id else (orgs[0]["id"] if orgs else None),
    }
