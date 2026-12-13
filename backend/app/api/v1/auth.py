from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.exc import SQLAlchemyError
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
from app.core.config import get_settings
from app.core.errors import UnauthorizedError
from app.core.rbac import Role
from app.infrastructure.db.models import User
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/auth", tags=["auth"])
REFRESH_COOKIE_NAME = "nexa_refresh_token"


def _set_refresh_cookie(response: Response, refresh_token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=settings.is_hosted_production,
        samesite="lax",
        max_age=settings.refresh_token_ttl_days * 86400,
        path="/api/v1/auth",
    )


def _clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        httponly=True,
        secure=settings.is_hosted_production,
        samesite="lax",
        path="/api/v1/auth",
    )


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
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthResponse:
    ip = request.client.host if request.client else None
    user, org, membership, access_token, refresh_token = auth_service.register_company_and_owner(
        db,
        email=payload.email,
        password=payload.password,
        full_name=payload.full_name,
        organization_name=payload.organization_name,
        ip_address=ip,
    )
    _set_refresh_cookie(response, refresh_token)
    return AuthResponse(
        user=UserSummary.model_validate(user),
        organizations=[_org_summary(org, membership)],
        active_organization_id=org.id,
        access_token=access_token,
        refresh_token=refresh_token,
    )


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthResponse:
    ip = request.client.host if request.client else None
    user, memberships, access_token, refresh_token = auth_service.authenticate_user(
        db, email=payload.email, password=payload.password, ip_address=ip
    )
    _set_refresh_cookie(response, refresh_token)
    orgs = [_org_summary(o, m) for o, m in memberships]
    return AuthResponse(
        user=UserSummary.model_validate(user),
        organizations=orgs,
        active_organization_id=orgs[0].id if orgs else None,
        access_token=access_token,
        refresh_token=refresh_token,
    )


@router.post("/demo-login", response_model=AuthResponse)
def demo_login(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthResponse:
    """One-click sign-in into an isolated demo procurement workspace (when DB & DEMO_LOGIN_ENABLED)."""
    settings = get_settings()
    if not settings.demo_login_enabled:
        raise HTTPException(status_code=404, detail="Demo workspace login is disabled.")
    ip = request.client.host if request.client else None
    demo_email = "demo@nukhba-procurement.sa"
    demo_secret = "DemoPass123!"
    try:
        try:
            user, memberships, access_token, refresh_token = auth_service.authenticate_user(
                db, email=demo_email, password=demo_secret, ip_address=ip
            )
            orgs = [_org_summary(o, m) for o, m in memberships]
            active_org_id = orgs[0].id if orgs else None
        except UnauthorizedError:
            user, org, membership, access_token, refresh_token = auth_service.register_company_and_owner(
                db,
                email=demo_email,
                password=demo_secret,
                full_name="طارق العتيبي",
                organization_name="شركة النخبة للتوريدات الصناعية",
                ip_address=ip,
            )
            orgs = [_org_summary(org, membership)]
            active_org_id = org.id
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="Workspace database is not connected in this deployment. Try the instant Simulator (/demo) with no login.",
        ) from exc

    _set_refresh_cookie(response, refresh_token)
    return AuthResponse(
        user=UserSummary.model_validate(user),
        organizations=orgs,
        active_organization_id=active_org_id,
        access_token=access_token,
        refresh_token=refresh_token,
    )


@router.post("/refresh", response_model=TokenPairResponse)
def refresh(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = None,
    db: Session = Depends(get_db),
) -> TokenPairResponse:
    ip = request.client.host if request.client else None
    raw_token = (payload.refresh_token if payload else None) or request.cookies.get(REFRESH_COOKIE_NAME)
    if not raw_token:
        raise UnauthorizedError("Missing refresh token.")
    access_token, refresh_token = auth_service.refresh_access_token(
        db, refresh_token=raw_token, ip_address=ip
    )
    _set_refresh_cookie(response, refresh_token)
    return TokenPairResponse(access_token=access_token, refresh_token=refresh_token)


@router.post("/logout", response_model=dict)
def logout(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = None,
    auth_info: tuple[User, object] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    user, _ = auth_info
    raw_token = (payload.refresh_token if payload else None) or request.cookies.get(REFRESH_COOKIE_NAME)
    revoked = auth_service.revoke_refresh_token(
        db,
        user_id=user.id,
        refresh_token=raw_token,
    )
    _clear_refresh_cookie(response)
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
