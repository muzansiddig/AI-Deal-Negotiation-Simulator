from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.core.rbac import Role
from app.domain.policies.models import AutonomyMode


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=200)
    organization_name: str = Field(min_length=2, max_length=200)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str


class UserSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    full_name: str
    is_active: bool
    created_at: datetime


class OrganizationSummary(BaseModel):
    id: UUID
    name: str
    slug: str
    plan_tier: str
    role: Role
    usage_limits: dict[str, Any]
    created_at: datetime


class AuthResponse(BaseModel):
    user: UserSummary
    organizations: list[OrganizationSummary]
    active_organization_id: UUID | None
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class TokenPairResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class OrganizationUpdateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=200)


class OrganizationPolicyResponse(BaseModel):
    organization_id: UUID
    autonomy_mode: AutonomyMode
    max_discount_pct: Decimal
    min_margin_pct: Decimal
    require_human_approval_above_discount_pct: Decimal
    approved_tone: str
    restricted_commitments: list[str]
    escalation_rules: dict[str, Any]
    updated_at: datetime


class OrganizationPolicyUpdateRequest(BaseModel):
    autonomy_mode: AutonomyMode
    max_discount_pct: Decimal = Field(ge=0, le=100)
    min_margin_pct: Decimal = Field(ge=0, le=100)
    require_human_approval_above_discount_pct: Decimal = Field(ge=0, le=100)
    approved_tone: str = Field(min_length=2, max_length=64)
    restricted_commitments: list[str] = Field(default_factory=list)
    escalation_rules: dict[str, Any] = Field(default_factory=dict)


class OrganizationDetailResponse(BaseModel):
    organization: OrganizationSummary
    policy: OrganizationPolicyResponse
    permissions: list[str]


class MemberResponse(BaseModel):
    membership_id: UUID
    user_id: UUID
    email: EmailStr
    full_name: str
    role: Role
    joined_at: datetime


class UpdateMemberRoleRequest(BaseModel):
    role: Role


class CreateInvitationRequest(BaseModel):
    email: EmailStr
    role: Role


class InvitationResponse(BaseModel):
    id: UUID
    organization_id: UUID
    email: EmailStr
    role: Role
    status: str
    expires_at: datetime
    accepted_at: datetime | None
    created_at: datetime
    # Returned once on creation so admin can deliver link / test acceptance
    invitation_token: str | None = None


class AcceptInvitationRequest(BaseModel):
    token: str = Field(min_length=16)


class AuditLogResponse(BaseModel):
    id: UUID
    organization_id: UUID
    actor_user_id: UUID | None
    actor_type: str
    action: str
    resource_type: str
    resource_id: str | None
    request_id: str | None
    ip_address: str | None
    metadata: dict[str, Any]
    created_at: datetime


class PaginatedAuditLogsResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[AuditLogResponse]
