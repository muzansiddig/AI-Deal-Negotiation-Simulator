from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.v1.deps import TenantContext, require_permission
from app.application import approval_service
from app.core.rbac import Permission
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/approvals", tags=["approvals"])


class ApprovalDecisionRequest(BaseModel):
    decision_note: str = Field(default="", max_length=1000)
    edited_reply: str | None = Field(default=None, max_length=4000)
    expected_content_sha256: str | None = Field(default=None, min_length=64, max_length=64)


class ApprovalResponse(BaseModel):
    id: UUID
    organization_id: UUID
    conversation_id: UUID | None
    deal_id: UUID | None
    session_id: UUID | None
    action_type: str
    reason: str
    risk_level: str
    proposed_payload: dict[str, Any]
    content_sha256: str | None
    status: str
    requested_by_type: str
    reviewed_by_user_id: UUID | None
    decision_note: str
    decided_at: datetime | None
    created_at: datetime


def _to_resp(a) -> ApprovalResponse:
    return ApprovalResponse(
        id=a.id,
        organization_id=a.organization_id,
        conversation_id=a.conversation_id,
        deal_id=a.deal_id,
        session_id=a.session_id,
        action_type=a.action_type,
        reason=a.reason,
        risk_level=a.risk_level,
        proposed_payload=a.proposed_payload_json or {},
        content_sha256=a.content_sha256,
        status=a.status,
        requested_by_type=a.requested_by_type,
        reviewed_by_user_id=a.reviewed_by_user_id,
        decision_note=a.decision_note or "",
        decided_at=a.decided_at,
        created_at=a.created_at,
    )


@router.get("", response_model=list[ApprovalResponse])
def list_approvals(
    status_filter: str | None = Query(default=None, alias="status"),
    ctx: TenantContext = Depends(require_permission(Permission.CONVERSATION_READ)),
    db: Session = Depends(get_db),
) -> list[ApprovalResponse]:
    items = approval_service.list_approvals(
        db, organization_id=ctx.organization_id, status=status_filter
    )
    return [_to_resp(a) for a in items]


@router.post("/{approval_id}/approve", response_model=dict)
def approve(
    approval_id: UUID,
    payload: ApprovalDecisionRequest,
    ctx: TenantContext = Depends(require_permission(Permission.APPROVAL_DECIDE)),
    db: Session = Depends(get_db),
) -> dict:
    req, msg = approval_service.approve_request(
        db,
        organization_id=ctx.organization_id,
        reviewer_user_id=ctx.user.id,
        approval_id=approval_id,
        decision_note=payload.decision_note,
        edited_reply=payload.edited_reply,
        expected_content_sha256=payload.expected_content_sha256,
        ip_address=ctx.ip_address,
    )
    return {
        "approval": _to_resp(req).model_dump(mode="json"),
        "executed_message_id": str(msg.id) if msg else None,
    }


@router.post("/{approval_id}/reject", response_model=ApprovalResponse)
def reject(
    approval_id: UUID,
    payload: ApprovalDecisionRequest,
    ctx: TenantContext = Depends(require_permission(Permission.APPROVAL_DECIDE)),
    db: Session = Depends(get_db),
) -> ApprovalResponse:
    req = approval_service.reject_request(
        db,
        organization_id=ctx.organization_id,
        reviewer_user_id=ctx.user.id,
        approval_id=approval_id,
        decision_note=payload.decision_note,
        ip_address=ctx.ip_address,
    )
    return _to_resp(req)
