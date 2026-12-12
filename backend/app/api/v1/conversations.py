from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.v1.deps import TenantContext, require_permission
from app.api.v1.schemas_m2 import (
    ConversationAssignRequest,
    ConversationCreateRequest,
    ConversationDetailResponse,
    ConversationEventResponse,
    ConversationStatusUpdateRequest,
    ConversationSummaryResponse,
    MessageCreateRequest,
    MessageResponse,
    PaginatedConversationsResponse,
)
from app.application import ai_communication_service, conversation_service
from app.core.rbac import Permission
from app.domain.conversations.state_machine import (
    ChannelProvider,
    ConversationPriority,
    ConversationStatus,
    InteractionType,
)
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/conversations", tags=["conversations"])


def _to_summary(conv) -> ConversationSummaryResponse:
    return ConversationSummaryResponse(
        id=conv.id,
        organization_id=conv.organization_id,
        customer_id=conv.customer_id,
        customer_name=conv.customer.display_name if conv.customer else "Unknown",
        provider=ChannelProvider(conv.provider),
        interaction_type=InteractionType(conv.interaction_type),
        subject=conv.subject or "",
        status=ConversationStatus(conv.status),
        priority=ConversationPriority(conv.priority),
        assigned_user_id=conv.assigned_user_id,
        tags=conv.tags_json or [],
        unread_count=conv.unread_count,
        summary=conv.summary,
        version=conv.version,
        last_message_at=conv.last_message_at,
        created_at=conv.created_at,
    )


def _to_message(msg) -> MessageResponse:
    return MessageResponse(
        id=msg.id,
        conversation_id=msg.conversation_id,
        external_message_id=msg.external_message_id,
        sender_type=msg.sender_type,
        sender_id=msg.sender_id,
        message_type=msg.message_type,
        content=msg.content,
        delivery_status=msg.delivery_status,
        created_at=msg.created_at,
    )


@router.get("", response_model=PaginatedConversationsResponse)
def list_conversations(
    status_filter: ConversationStatus | None = Query(default=None, alias="status"),
    priority: ConversationPriority | None = Query(default=None),
    provider: ChannelProvider | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission(Permission.CONVERSATION_READ)),
    db: Session = Depends(get_db),
) -> PaginatedConversationsResponse:
    items, total = conversation_service.list_conversations(
        db,
        organization_id=ctx.organization_id,
        status=status_filter,
        priority=priority,
        provider=provider,
        search=search,
        limit=limit,
        offset=offset,
    )
    return PaginatedConversationsResponse(
        total=total, limit=limit, offset=offset, items=[_to_summary(c) for c in items]
    )


@router.post("", response_model=ConversationSummaryResponse, status_code=status.HTTP_201_CREATED)
def create_conversation(
    payload: ConversationCreateRequest,
    ctx: TenantContext = Depends(require_permission(Permission.CONVERSATION_WRITE)),
    db: Session = Depends(get_db),
) -> ConversationSummaryResponse:
    conv = conversation_service.create_conversation(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        customer_id=payload.customer_id,
        provider=payload.provider,
        interaction_type=payload.interaction_type,
        subject=payload.subject,
        priority=payload.priority,
        initial_message=payload.initial_message,
        initial_sender_type=payload.initial_sender_type,
        tags=payload.tags,
        ip_address=ctx.ip_address,
    )
    return _to_summary(conv)


@router.get("/{conversation_id}", response_model=ConversationDetailResponse)
def get_conversation(
    conversation_id: UUID,
    ctx: TenantContext = Depends(require_permission(Permission.CONVERSATION_READ)),
    db: Session = Depends(get_db),
) -> ConversationDetailResponse:
    conv, messages, events = conversation_service.get_conversation_detail(
        db, organization_id=ctx.organization_id, conversation_id=conversation_id
    )
    return ConversationDetailResponse(
        conversation=_to_summary(conv),
        messages=[_to_message(m) for m in messages],
        events=[
            ConversationEventResponse(
                id=e.id,
                event_type=e.event_type,
                actor_user_id=e.actor_user_id,
                from_status=e.from_status,
                to_status=e.to_status,
                metadata=e.metadata_json or {},
                created_at=e.created_at,
            )
            for e in events
        ],
    )


@router.post("/{conversation_id}/messages", response_model=MessageResponse, status_code=status.HTTP_201_CREATED)
def send_message(
    conversation_id: UUID,
    payload: MessageCreateRequest,
    ctx: TenantContext = Depends(require_permission(Permission.CONVERSATION_WRITE)),
    db: Session = Depends(get_db),
) -> MessageResponse:
    msg, _ = conversation_service.post_message(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        conversation_id=conversation_id,
        content=payload.content,
        sender_type=payload.sender_type,
        message_type=payload.message_type,
        external_message_id=payload.external_message_id,
        ip_address=ctx.ip_address,
    )
    return _to_message(msg)


@router.post("/{conversation_id}/status", response_model=ConversationSummaryResponse)
def change_status(
    conversation_id: UUID,
    payload: ConversationStatusUpdateRequest,
    ctx: TenantContext = Depends(require_permission(Permission.CONVERSATION_WRITE)),
    db: Session = Depends(get_db),
) -> ConversationSummaryResponse:
    conv = conversation_service.transition_conversation_status(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        conversation_id=conversation_id,
        target_status=payload.status,
        expected_version=payload.expected_version,
        reason=payload.reason,
        ip_address=ctx.ip_address,
    )
    return _to_summary(conv)


@router.post("/{conversation_id}/assign", response_model=ConversationSummaryResponse)
def assign(
    conversation_id: UUID,
    payload: ConversationAssignRequest,
    ctx: TenantContext = Depends(require_permission(Permission.CONVERSATION_WRITE)),
    db: Session = Depends(get_db),
) -> ConversationSummaryResponse:
    conv = conversation_service.assign_conversation(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        conversation_id=conversation_id,
        assigned_user_id=payload.assigned_user_id,
        ip_address=ctx.ip_address,
    )
    return _to_summary(conv)


class AiSuggestRequest(BaseModel):
    override_discount_pct: Decimal | None = Field(default=None, ge=0, le=100)
    approved_candidate: dict | None = None


class ExtractOfferRequest(BaseModel):
    expected_currency: str | None = Field(default=None, min_length=3, max_length=3)


@router.post("/{conversation_id}/ai-suggest", response_model=dict)
def ai_suggest_reply(
    conversation_id: UUID,
    payload: AiSuggestRequest = AiSuggestRequest(),
    ctx: TenantContext = Depends(require_permission(Permission.CONVERSATION_WRITE)),
    db: Session = Depends(get_db),
) -> dict:
    return ai_communication_service.suggest_conversation_reply(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        conversation_id=conversation_id,
        override_discount_pct=payload.override_discount_pct,
        approved_candidate=payload.approved_candidate,
        ip_address=ctx.ip_address,
    )


@router.post("/{conversation_id}/extract-offer", response_model=dict)
def extract_offer_from_conversation(
    conversation_id: UUID,
    payload: ExtractOfferRequest = ExtractOfferRequest(),
    ctx: TenantContext = Depends(require_permission(Permission.CONVERSATION_READ)),
    db: Session = Depends(get_db),
) -> dict:
    return ai_communication_service.extract_conversation_offer(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        conversation_id=conversation_id,
        expected_currency=payload.expected_currency,
        ip_address=ctx.ip_address,
    )


@router.post("/{conversation_id}/attachments/ingest", response_model=dict, status_code=status.HTTP_201_CREATED)
async def ingest_offer_attachment(
    conversation_id: UUID,
    file: UploadFile = File(...),
    expected_currency: str | None = Form(default=None),
    ctx: TenantContext = Depends(require_permission(Permission.CONVERSATION_WRITE)),
    db: Session = Depends(get_db),
) -> dict:
    raw_bytes = await file.read()
    return ai_communication_service.ingest_conversation_attachment(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        conversation_id=conversation_id,
        filename=file.filename or "attachment",
        raw_bytes=raw_bytes,
        content_type=file.content_type,
        expected_currency=expected_currency,
        ip_address=ctx.ip_address,
    )


@router.get("/{conversation_id}/attachments", response_model=list[dict])
def get_offer_attachments(
    conversation_id: UUID,
    ctx: TenantContext = Depends(require_permission(Permission.CONVERSATION_READ)),
    db: Session = Depends(get_db),
) -> list[dict]:
    return ai_communication_service.list_conversation_attachments(
        db,
        organization_id=ctx.organization_id,
        conversation_id=conversation_id,
    )
