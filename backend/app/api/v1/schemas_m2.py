from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.domain.conversations.state_machine import (
    ChannelProvider,
    ConversationPriority,
    ConversationStatus,
    InteractionType,
)
from app.domain.customers.provenance import DataProvenance
from app.domain.leads.scoring import LeadStatus


# ---------- CUSTOMERS ----------
class AttributeEntrySchema(BaseModel):
    value: Any
    provenance: DataProvenance = DataProvenance.CUSTOMER_PROVIDED
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class CustomerIdentityCreateRequest(BaseModel):
    provider: ChannelProvider
    external_sender_id: str = Field(min_length=1, max_length=200)
    display_handle: str | None = Field(default=None, max_length=200)


class CustomerIdentityResponse(BaseModel):
    id: UUID
    provider: ChannelProvider
    external_sender_id: str
    display_handle: str | None
    created_at: datetime


class CustomerCreateRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=200)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=64)
    attributes: dict[str, AttributeEntrySchema] = Field(default_factory=dict)
    preferences: dict[str, Any] = Field(default_factory=dict)
    interests: list[str] = Field(default_factory=list)
    objections: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    notes: str = ""

    @field_validator("display_name")
    @classmethod
    def _non_blank_display_name(cls, v: str) -> str:
        stripped = v.strip()
        if not stripped:
            raise ValueError("display_name must not be blank.")
        return stripped


class CustomerUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=64)
    attributes: dict[str, AttributeEntrySchema] | None = None
    allow_provenance_downgrade: bool = False
    preferences: dict[str, Any] | None = None
    interests: list[str] | None = None
    objections: list[str] | None = None
    tags: list[str] | None = None
    notes: str | None = None

    @field_validator("display_name")
    @classmethod
    def _non_blank_optional_display_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        stripped = v.strip()
        if not stripped:
            raise ValueError("display_name must not be blank.")
        return stripped


class CustomerResponse(BaseModel):
    id: UUID
    organization_id: UUID
    display_name: str
    email: str | None
    phone: str | None
    attributes: dict[str, Any]
    preferences: dict[str, Any]
    interests: list[str]
    objections: list[str]
    tags: list[str]
    notes: str
    identities: list[CustomerIdentityResponse]
    created_at: datetime
    updated_at: datetime


class PaginatedCustomersResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[CustomerResponse]


# ---------- CONVERSATIONS & MESSAGES ----------
class ConversationCreateRequest(BaseModel):
    customer_id: UUID
    provider: ChannelProvider = ChannelProvider.WEB
    interaction_type: InteractionType = InteractionType.PRIVATE_MESSAGE
    subject: str = Field(default="", max_length=250)
    priority: ConversationPriority = ConversationPriority.NORMAL
    initial_message: str | None = None
    initial_sender_type: str = Field(default="CUSTOMER", pattern="^(CUSTOMER|HUMAN_AGENT)$")
    tags: list[str] = Field(default_factory=list)


class MessageCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=8000)
    sender_type: str = Field(default="HUMAN_AGENT", pattern="^(CUSTOMER|HUMAN_AGENT)$")
    message_type: str = Field(default="TEXT", pattern="^(TEXT|INTERNAL_NOTE)$")
    external_message_id: str | None = Field(default=None, max_length=200)

    @field_validator("content")
    @classmethod
    def _non_blank_content(cls, v: str) -> str:
        stripped = v.strip()
        if not stripped:
            raise ValueError("Message content must not be blank.")
        return stripped


class ConversationStatusUpdateRequest(BaseModel):
    status: ConversationStatus
    expected_version: int = Field(ge=1)
    reason: str | None = Field(default=None, max_length=500)


class ConversationAssignRequest(BaseModel):
    assigned_user_id: UUID | None = None


class MessageResponse(BaseModel):
    id: UUID
    conversation_id: UUID
    external_message_id: str | None
    sender_type: str
    sender_id: str | None
    message_type: str
    content: str
    delivery_status: str
    created_at: datetime


class ConversationEventResponse(BaseModel):
    id: UUID
    event_type: str
    actor_user_id: UUID | None
    from_status: str | None
    to_status: str | None
    metadata: dict[str, Any]
    created_at: datetime


class ConversationSummaryResponse(BaseModel):
    id: UUID
    organization_id: UUID
    customer_id: UUID
    customer_name: str
    provider: ChannelProvider
    interaction_type: InteractionType
    subject: str
    status: ConversationStatus
    priority: ConversationPriority
    assigned_user_id: UUID | None
    tags: list[str]
    unread_count: int
    summary: str | None
    version: int
    last_message_at: datetime
    created_at: datetime


class ConversationDetailResponse(BaseModel):
    conversation: ConversationSummaryResponse
    messages: list[MessageResponse]
    events: list[ConversationEventResponse]


class PaginatedConversationsResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[ConversationSummaryResponse]


# ---------- LEADS ----------
MAX_LEAD_ESTIMATED_VALUE = Decimal("999999999999.99")


class LeadCreateRequest(BaseModel):
    customer_id: UUID
    conversation_id: UUID | None = None
    source: str = Field(default="INBOX", max_length=64)
    estimated_value: Decimal = Field(default=Decimal("0"), ge=0, le=MAX_LEAD_ESTIMATED_VALUE)
    currency: str = Field(default="USD", min_length=3, max_length=8)
    expected_close_date: date | None = None
    has_confirmed_budget: bool = False
    is_decision_maker: bool = False
    has_clear_need: bool = False
    timeline_days: int | None = Field(default=None, ge=1, le=3650)
    tags: list[str] = Field(default_factory=list)


class LeadUpdateRequest(BaseModel):
    status: LeadStatus | None = None
    estimated_value: Decimal | None = Field(default=None, ge=0, le=MAX_LEAD_ESTIMATED_VALUE)
    expected_close_date: date | None = None
    has_confirmed_budget: bool | None = None
    is_decision_maker: bool | None = None
    has_clear_need: bool | None = None
    timeline_days: int | None = Field(default=None, ge=1, le=3650)
    tags: list[str] | None = None


class LeadResponse(BaseModel):
    id: UUID
    organization_id: UUID
    customer_id: UUID
    customer_name: str
    conversation_id: UUID | None
    source: str
    status: LeadStatus
    qualification_score: int
    score_breakdown: list[dict[str, Any]]
    criteria: dict[str, Any]
    assigned_user_id: UUID | None
    estimated_value: Decimal
    currency: str
    expected_close_date: date | None
    tags: list[str]
    created_at: datetime
    updated_at: datetime


class PaginatedLeadsResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[LeadResponse]
