from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.v1.deps import TenantContext, require_permission
from app.api.v1.schemas_m2 import (
    CustomerCreateRequest,
    CustomerIdentityCreateRequest,
    CustomerIdentityResponse,
    CustomerResponse,
    CustomerUpdateRequest,
    PaginatedCustomersResponse,
)
from app.application import customer_service
from app.core.rbac import Permission
from app.domain.conversations.state_machine import ChannelProvider
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/customers", tags=["customers"])


def _to_customer_response(c) -> CustomerResponse:
    return CustomerResponse(
        id=c.id,
        organization_id=c.organization_id,
        display_name=c.display_name,
        email=c.email,
        phone=c.phone,
        attributes=c.attributes_json or {},
        preferences=c.preferences_json or {},
        interests=c.interests_json or [],
        objections=c.objections_json or [],
        tags=c.tags_json or [],
        notes=c.notes or "",
        identities=[
            CustomerIdentityResponse(
                id=i.id,
                provider=ChannelProvider(i.provider),
                external_sender_id=i.external_sender_id,
                display_handle=i.display_handle,
                created_at=i.created_at,
            )
            for i in (c.identities or [])
        ],
        created_at=c.created_at,
        updated_at=c.updated_at,
    )


@router.get("", response_model=PaginatedCustomersResponse)
def list_customers(
    search: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission(Permission.CONVERSATION_READ)),
    db: Session = Depends(get_db),
) -> PaginatedCustomersResponse:
    items, total = customer_service.list_customers(
        db, organization_id=ctx.organization_id, search=search, limit=limit, offset=offset
    )
    return PaginatedCustomersResponse(
        total=total, limit=limit, offset=offset, items=[_to_customer_response(c) for c in items]
    )


@router.post("", response_model=CustomerResponse, status_code=status.HTTP_201_CREATED)
def create_customer(
    payload: CustomerCreateRequest,
    ctx: TenantContext = Depends(require_permission(Permission.CONVERSATION_WRITE)),
    db: Session = Depends(get_db),
) -> CustomerResponse:
    c = customer_service.create_customer(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        display_name=payload.display_name,
        email=str(payload.email) if payload.email else None,
        phone=payload.phone,
        attributes={k: v.model_dump() for k, v in payload.attributes.items()},
        preferences=payload.preferences,
        interests=payload.interests,
        objections=payload.objections,
        tags=payload.tags,
        notes=payload.notes,
        ip_address=ctx.ip_address,
    )
    return _to_customer_response(c)


@router.get("/{customer_id}", response_model=CustomerResponse)
def get_customer(
    customer_id: UUID,
    ctx: TenantContext = Depends(require_permission(Permission.CONVERSATION_READ)),
    db: Session = Depends(get_db),
) -> CustomerResponse:
    c = customer_service.get_customer(db, organization_id=ctx.organization_id, customer_id=customer_id)
    return _to_customer_response(c)


@router.patch("/{customer_id}", response_model=CustomerResponse)
def update_customer(
    customer_id: UUID,
    payload: CustomerUpdateRequest,
    ctx: TenantContext = Depends(require_permission(Permission.CONVERSATION_WRITE)),
    db: Session = Depends(get_db),
) -> CustomerResponse:
    c = customer_service.update_customer(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        customer_id=customer_id,
        display_name=payload.display_name,
        email=str(payload.email) if payload.email is not None else None,
        phone=payload.phone,
        attributes={k: v.model_dump() for k, v in payload.attributes.items()} if payload.attributes is not None else None,
        allow_provenance_downgrade=payload.allow_provenance_downgrade,
        preferences=payload.preferences,
        interests=payload.interests,
        objections=payload.objections,
        tags=payload.tags,
        notes=payload.notes,
        ip_address=ctx.ip_address,
    )
    return _to_customer_response(c)


@router.post("/{customer_id}/identities", response_model=CustomerIdentityResponse, status_code=status.HTTP_201_CREATED)
def link_identity(
    customer_id: UUID,
    payload: CustomerIdentityCreateRequest,
    ctx: TenantContext = Depends(require_permission(Permission.CONVERSATION_WRITE)),
    db: Session = Depends(get_db),
) -> CustomerIdentityResponse:
    ident = customer_service.link_customer_identity(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        customer_id=customer_id,
        provider=payload.provider,
        external_sender_id=payload.external_sender_id,
        display_handle=payload.display_handle,
        ip_address=ctx.ip_address,
    )
    return CustomerIdentityResponse(
        id=ident.id,
        provider=ChannelProvider(ident.provider),
        external_sender_id=ident.external_sender_id,
        display_handle=ident.display_handle,
        created_at=ident.created_at,
    )
