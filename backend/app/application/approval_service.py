from datetime import datetime, timezone
import json
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.audit_service import record_audit_event
from app.core.config import get_settings
from app.core.errors import ConflictError, NotFoundError
from app.core.security import decrypt_secret
from app.domain.policies.approval_integrity import (
    compute_payload_sha256,
    validate_edited_reply_against_policy,
    verify_approval_content_hash,
)
from app.infrastructure.db.models import (
    ApprovalRequest,
    ConnectedAccount,
    Conversation,
    CustomerIdentity,
    Message,
    OrganizationPolicy,
)
from app.infrastructure.integrations import TelegramChannelAdapter


def list_approvals(
    db: Session,
    *,
    organization_id: UUID,
    status: str | None = None,
    limit: int = 50,
) -> list[ApprovalRequest]:
    q = select(ApprovalRequest).where(ApprovalRequest.organization_id == organization_id)
    if status:
        q = q.where(ApprovalRequest.status == status)
    return list(db.scalars(q.order_by(ApprovalRequest.created_at.desc()).limit(limit)).all())


def _dispatch_external_reply_if_connected(
    db: Session,
    *,
    organization_id: UUID,
    conv: Conversation,
    reply_content: str,
) -> tuple[str, dict]:
    """Dispatch approved outbound replies through the connected external channel adapter when applicable."""
    if conv.provider != "TELEGRAM":
        return "SENT", {"delivery_mode": "INTERNAL_WEB"}

    account = db.scalar(
        select(ConnectedAccount)
        .where(
            ConnectedAccount.organization_id == organization_id,
            ConnectedAccount.provider == "TELEGRAM",
            ConnectedAccount.status == "CONNECTED",
        )
        .order_by(ConnectedAccount.created_at.desc())
    )
    identity = db.scalar(
        select(CustomerIdentity).where(
            CustomerIdentity.organization_id == organization_id,
            CustomerIdentity.customer_id == conv.customer_id,
            CustomerIdentity.provider == "TELEGRAM",
        )
    )
    if account is None or identity is None:
        return "QUEUED", {
            "delivery_mode": "NO_ACTIVE_CHANNEL_ACCOUNT",
            "detail": "Approved reply saved internally; no connected Telegram account or customer chat ID linked.",
        }

    chat_id = str(identity.metadata_json.get("telegram_chat_id") or identity.external_sender_id)
    creds = json.loads(decrypt_secret(account.credentials_encrypted))
    adapter = TelegramChannelAdapter()
    send_res = adapter.send_message(
        credentials=creds,
        external_chat_id=chat_id,
        text=reply_content,
        live_delivery=get_settings().telegram_live_delivery,
    )
    delivery_status = (
        "SENT" if send_res.delivered else ("QUEUED" if send_res.mode == "OFFLINE_RECORDED" else "FAILED")
    )
    return delivery_status, {
        "provider": "TELEGRAM",
        "connected_account_id": str(account.id),
        "delivery_mode": send_res.mode,
        "external_message_id": send_res.external_message_id,
        "error_code": send_res.error_code,
        "error_message": send_res.error_message,
    }


def approve_request(
    db: Session,
    *,
    organization_id: UUID,
    reviewer_user_id: UUID,
    approval_id: UUID,
    decision_note: str = "",
    edited_reply: str | None = None,
    expected_content_sha256: str | None = None,
    ip_address: str | None = None,
) -> tuple[ApprovalRequest, Message | None]:
    # Lock approval row atomically to prevent concurrent duplicate approvals/dispatches
    req = db.scalar(
        select(ApprovalRequest)
        .where(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.organization_id == organization_id,
        )
        .with_for_update()
    )
    if req is None:
        raise NotFoundError("Approval request not found.")
    if req.status != "PENDING":
        raise ConflictError(f"Approval request is already {req.status}.")

    now = datetime.now(timezone.utc)
    if req.expires_at is not None and req.expires_at < now:
        req.status = "EXPIRED"
        db.flush()
        db.commit()
        raise ConflictError("Approval request has expired.")

    payload = dict(req.proposed_payload_json or {})
    stored_hash = req.content_sha256 or compute_payload_sha256(payload)
    verify_approval_content_hash(stored_hash, expected_content_sha256)

    # Re-validate human-edited reply against organization restricted commitments & sanitizer
    validated_edited: str | None = None
    if edited_reply is not None:
        policy = db.scalar(
            select(OrganizationPolicy).where(OrganizationPolicy.organization_id == organization_id)
        )
        restricted = list(policy.restricted_commitments_json or []) if policy else []
        validated_edited = validate_edited_reply_against_policy(
            edited_reply, restricted_commitments=restricted
        )

    req.status = "APPROVED"
    req.content_sha256 = stored_hash
    req.reviewed_by_user_id = reviewer_user_id
    req.decision_note = decision_note.strip() or "Approved by reviewer"
    req.decided_at = now

    posted_message: Message | None = None

    # Execute approved AI reply into the conversation (and external channel if connected)
    if req.action_type == "SEND_AI_REPLY" and req.conversation_id is not None:
        conv = db.scalar(
            select(Conversation)
            .where(
                Conversation.id == req.conversation_id,
                Conversation.organization_id == organization_id,
            )
            .with_for_update()
        )
        if conv is not None:
            reply_content = (validated_edited or payload.get("proposed_reply") or "").strip()
            if reply_content:
                delivery_status, dispatch_meta = _dispatch_external_reply_if_connected(
                    db,
                    organization_id=organization_id,
                    conv=conv,
                    reply_content=reply_content,
                )
                posted_message = Message(
                    organization_id=organization_id,
                    conversation_id=conv.id,
                    external_message_id=dispatch_meta.get("external_message_id"),
                    sender_type="AI_AGENT",
                    sender_id=str(reviewer_user_id),
                    message_type="TEXT",
                    content=reply_content,
                    delivery_status=delivery_status,
                    metadata_json={
                        "approval_request_id": str(req.id),
                        "approved_content_sha256": stored_hash,
                        "human_edited": bool(
                            validated_edited and validated_edited != payload.get("proposed_reply")
                        ),
                        **dispatch_meta,
                    },
                )
                db.add(posted_message)
                conv.last_message_at = now
                conv.unread_count = 0
                conv.version += 1

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=reviewer_user_id,
        action="approval.approved",
        resource_type="approval_request",
        resource_id=str(req.id),
        ip_address=ip_address,
        metadata={
            "action_type": req.action_type,
            "risk_level": req.risk_level,
            "content_sha256": stored_hash,
            "human_edited": validated_edited is not None,
        },
    )
    db.flush()
    db.refresh(req)
    if posted_message is not None:
        db.refresh(posted_message)
    db.commit()
    return req, posted_message


def reject_request(
    db: Session,
    *,
    organization_id: UUID,
    reviewer_user_id: UUID,
    approval_id: UUID,
    decision_note: str = "",
    ip_address: str | None = None,
) -> ApprovalRequest:
    req = db.scalar(
        select(ApprovalRequest)
        .where(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.organization_id == organization_id,
        )
        .with_for_update()
    )
    if req is None:
        raise NotFoundError("Approval request not found.")
    if req.status != "PENDING":
        raise ConflictError(f"Approval request is already {req.status}.")

    req.status = "REJECTED"
    req.reviewed_by_user_id = reviewer_user_id
    req.decision_note = decision_note.strip() or "Rejected by reviewer"
    req.decided_at = datetime.now(timezone.utc)

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=reviewer_user_id,
        action="approval.rejected",
        resource_type="approval_request",
        resource_id=str(req.id),
        ip_address=ip_address,
        metadata={"action_type": req.action_type, "note": req.decision_note},
    )
    db.flush()
    db.refresh(req)
    db.commit()
    return req
