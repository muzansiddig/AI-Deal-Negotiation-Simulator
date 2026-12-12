from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.audit_service import record_audit_event
from app.application.knowledge_service import search_knowledge_chunks
from app.application.organization_service import get_organization_with_policy
from app.core.errors import NotFoundError
from app.domain.conversations.state_machine import ConversationStatus
from app.domain.policies.approval_integrity import compute_payload_sha256
from app.domain.policies.autonomy import evaluate_autonomy_decision
from app.infrastructure.ai.attachments import ingest_attachment_and_extract_offer
from app.infrastructure.ai.extractor import extract_offer_hybrid
from app.infrastructure.ai.provider import LLMProvider, generate_grounded_reply
from app.infrastructure.db.models import (
    AiUsageLog,
    ApprovalRequest,
    Conversation,
    ConversationEvent,
    Message,
    OfferAttachment,
)


def suggest_conversation_reply(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    conversation_id: UUID,
    override_discount_pct: Decimal | None = None,
    approved_candidate: dict | None = None,
    provider: LLMProvider | None = None,
    ip_address: str | None = None,
) -> dict:
    conv = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == organization_id,
        )
    )
    if conv is None:
        raise NotFoundError("Conversation not found.")

    _, policy = get_organization_with_policy(db, organization_id=organization_id)

    messages = list(
        db.scalars(
            select(Message)
            .where(
                Message.organization_id == organization_id,
                Message.conversation_id == conversation_id,
                Message.message_type == "TEXT",
            )
            .order_by(Message.created_at.asc())
        ).all()
    )
    customer_texts = [m.content for m in messages if m.sender_type == "CUSTOMER"]
    query_seed = customer_texts[-1] if customer_texts else (conv.subject or "pricing")

    # Tenant-scoped KB retrieval (PostgreSQL FTS + RLS)
    kb_chunks = search_knowledge_chunks(db, organization_id=organization_id, query_text=query_seed, limit=4)

    gen = generate_grounded_reply(
        customer_messages=customer_texts or [conv.subject or "General inquiry"],
        kb_chunks=kb_chunks,
        approved_tone=policy.approved_tone,
        max_discount_pct=policy.max_discount_pct,
        approved_candidate=approved_candidate,
        provider=provider,
    )

    proposed_discount = (
        override_discount_pct if override_discount_pct is not None else gen.output.proposed_discount_pct
    )

    # Record real AI usage telemetry
    usage = AiUsageLog(
        organization_id=organization_id,
        provider=gen.provider,
        model=gen.model,
        prompt_version=gen.prompt_version,
        operation="conversation_reply_suggestion",
        input_tokens=gen.input_tokens,
        output_tokens=gen.output_tokens,
        estimated_cost_usd=gen.estimated_cost_usd,
        latency_ms=gen.latency_ms,
        validation_failed=gen.validation_failed,
        injection_detected=gen.injection_detected,
    )
    db.add(usage)

    # Backend-enforced Autonomy Mode check
    autonomy = evaluate_autonomy_decision(
        autonomy_mode=policy.autonomy_mode,
        max_discount_pct=policy.max_discount_pct,
        approval_discount_threshold_pct=policy.require_human_approval_above_discount_pct,
        restricted_commitments=policy.restricted_commitments_json or [],
        proposed_discount_pct=proposed_discount,
        confidence=gen.output.confidence,
        requires_escalation=gen.output.requires_escalation,
        injection_detected=gen.injection_detected,
        proposed_reply=gen.output.proposed_reply,
    )

    now = datetime.now(timezone.utc)
    sent_message: Message | None = None
    approval_req: ApprovalRequest | None = None

    if autonomy.execute_automatically:
        sent_message = Message(
            organization_id=organization_id,
            conversation_id=conv.id,
            sender_type="AI_AGENT",
            sender_id=gen.model,
            message_type="TEXT",
            content=gen.output.proposed_reply,
            delivery_status="SENT",
            metadata_json={
                "provider": gen.provider,
                "intent": gen.output.intent.value,
                "confidence": gen.output.confidence,
                "grounded_chunk_ids": gen.output.grounded_chunk_ids,
            },
        )
        db.add(sent_message)
        conv.last_message_at = now
        conv.unread_count = 0
        conv.version += 1
        execution_status = "SENT_AUTOMATICALLY"
    else:
        proposed_payload = {
            "proposed_reply": gen.output.proposed_reply,
            "intent": gen.output.intent.value,
            "confidence": gen.output.confidence,
            "proposed_discount_pct": str(proposed_discount),
            "grounded_chunk_ids": gen.output.grounded_chunk_ids,
            "injection_detected": gen.injection_detected,
        }
        approval_req = ApprovalRequest(
            organization_id=organization_id,
            conversation_id=conv.id,
            action_type="SEND_AI_REPLY",
            reason=autonomy.reason,
            risk_level=autonomy.risk_level,
            proposed_payload_json=proposed_payload,
            content_sha256=compute_payload_sha256(proposed_payload),
            status="PENDING",
            requested_by_type="AI_AGENT",
            requested_by_user_id=actor_user_id,
            expires_at=now + timedelta(hours=48),
        )
        db.add(approval_req)

        if autonomy.escalate_to_human and conv.status not in (
            ConversationStatus.WAITING_FOR_HUMAN.value,
            ConversationStatus.RESOLVED.value,
            ConversationStatus.CLOSED.value,
        ):
            prev_status = conv.status
            conv.status = ConversationStatus.WAITING_FOR_HUMAN.value
            conv.version += 1
            db.add(
                ConversationEvent(
                    organization_id=organization_id,
                    conversation_id=conv.id,
                    actor_user_id=actor_user_id,
                    event_type="AI_ESCALATED_TO_HUMAN",
                    from_status=prev_status,
                    to_status=conv.status,
                    metadata_json={"reason": autonomy.reason, "injection_detected": gen.injection_detected},
                )
            )
        execution_status = "PENDING_APPROVAL"

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="ai.reply_suggested",
        resource_type="conversation",
        resource_id=str(conv.id),
        ip_address=ip_address,
        metadata={
            "execution_status": execution_status,
            "autonomy_mode": policy.autonomy_mode,
            "provider": gen.provider,
            "injection_detected": gen.injection_detected,
            "blocked_by_policy": autonomy.blocked_by_policy,
        },
    )
    db.flush()
    if sent_message is not None:
        db.refresh(sent_message)
    if approval_req is not None:
        db.refresh(approval_req)
    db.commit()

    return {
        "execution_status": execution_status,
        "autonomy_decision": asdict(autonomy),
        "suggestion": gen.output.model_dump(mode="json"),
        "provider": gen.provider,
        "model": gen.model,
        "injection_detected": gen.injection_detected,
        "matched_injection_rules": gen.matched_injection_rules,
        "retrieved_chunks": kb_chunks,
        "sent_message_id": str(sent_message.id) if sent_message else None,
        "approval_request_id": str(approval_req.id) if approval_req else None,
    }


def extract_conversation_offer(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    conversation_id: UUID,
    expected_currency: str | None = None,
    provider: LLMProvider | None = None,
    ip_address: str | None = None,
) -> dict:
    """Run the 5-stage Hybrid Extraction Pipeline on a conversation and persist AI usage telemetry."""
    conv = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == organization_id,
        )
    )
    if conv is None:
        raise NotFoundError("Conversation not found.")

    messages = list(
        db.scalars(
            select(Message)
            .where(
                Message.organization_id == organization_id,
                Message.conversation_id == conversation_id,
                Message.sender_type == "CUSTOMER",
                Message.message_type == "TEXT",
            )
            .order_by(Message.created_at.asc())
        ).all()
    )
    supplier_msgs = [{"id": str(m.id), "content": m.content} for m in messages]
    extracted = extract_offer_hybrid(
        supplier_msgs,
        expected_currency=expected_currency,
        provider=provider,
        context={"conversation_id": str(conversation_id)},
    )

    usage = AiUsageLog(
        organization_id=organization_id,
        provider=extracted.provider,
        model=extracted.model,
        prompt_version=extracted.prompt_version,
        operation="commercial_offer_extraction",
        input_tokens=extracted.input_tokens,
        output_tokens=extracted.output_tokens,
        estimated_cost_usd=extracted.estimated_cost_usd,
        latency_ms=extracted.latency_ms,
        validation_failed=extracted.validation_failed,
        injection_detected=extracted.injection_detected,
    )
    db.add(usage)

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="ai.offer_extracted",
        resource_type="conversation",
        resource_id=str(conversation_id),
        ip_address=ip_address,
        metadata={
            "provider": extracted.provider,
            "model": extracted.model,
            "extraction_mode": extracted.extraction_mode,
            "injection_detected": extracted.injection_detected,
            "requires_human_review": extracted.requires_human_review,
            "conflicts_count": len(extracted.conflicts),
            "dropped_unverified_spans": extracted.dropped_unverified_spans,
        },
    )
    db.flush()
    db.commit()
    return extracted.model_dump(mode="json")


def ingest_conversation_attachment(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    conversation_id: UUID,
    filename: str,
    raw_bytes: bytes,
    content_type: str | None = None,
    expected_currency: str | None = None,
    provider: LLMProvider | None = None,
    ip_address: str | None = None,
) -> dict:
    """Ingest a PDF/XLSX/DOCX supplier attachment, preserve page/cell provenance, and run hybrid extraction."""
    conv = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == organization_id,
        )
    )
    if conv is None:
        raise NotFoundError("Conversation not found.")

    parsed, extracted = ingest_attachment_and_extract_offer(
        filename=filename,
        raw_bytes=raw_bytes,
        content_type=content_type,
        expected_currency=expected_currency,
        provider=provider,
    )

    evidence_map = [
        {"source_ref": seg.source_ref, "location_type": seg.location_type, "text": seg.text}
        for seg in parsed.segments
    ]
    extracted_payload = extracted.model_dump(mode="json")

    msg = Message(
        organization_id=organization_id,
        conversation_id=conversation_id,
        sender_type="CUSTOMER",
        sender_id=str(actor_user_id),
        message_type="ATTACHMENT",
        content=parsed.combined_text[:10_000] or f"Uploaded attachment: {parsed.filename}",
        attachments_json=[
            {
                "filename": parsed.filename,
                "content_type": parsed.content_type,
                "byte_size": parsed.byte_size,
                "file_sha256": parsed.file_sha256,
                "segment_count": len(parsed.segments),
            }
        ],
        delivery_status="RECEIVED",
        metadata_json={"source_file": parsed.filename, "file_sha256": parsed.file_sha256},
    )
    db.add(msg)
    db.flush()

    attachment = OfferAttachment(
        organization_id=organization_id,
        conversation_id=conversation_id,
        message_id=msg.id,
        filename=parsed.filename,
        content_type=parsed.content_type,
        file_sha256=parsed.file_sha256,
        byte_size=parsed.byte_size,
        extracted_text=parsed.combined_text,
        evidence_map_json=evidence_map,
        extraction_result_json=extracted_payload,
        uploaded_by_user_id=actor_user_id,
    )
    db.add(attachment)

    db.add(
        AiUsageLog(
            organization_id=organization_id,
            provider=extracted.provider,
            model=extracted.model,
            prompt_version=extracted.prompt_version,
            operation="attachment_offer_extraction",
            input_tokens=extracted.input_tokens,
            output_tokens=extracted.output_tokens,
            estimated_cost_usd=extracted.estimated_cost_usd,
            latency_ms=extracted.latency_ms,
            validation_failed=extracted.validation_failed,
            injection_detected=extracted.injection_detected,
        )
    )

    conv.last_message_at = datetime.now(timezone.utc)
    conv.version += 1

    db.flush()
    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="conversation.attachment_ingested",
        resource_type="offer_attachment",
        resource_id=str(attachment.id),
        ip_address=ip_address,
        metadata={
            "conversation_id": str(conversation_id),
            "filename": parsed.filename,
            "byte_size": parsed.byte_size,
            "file_sha256": parsed.file_sha256,
            "segment_count": len(parsed.segments),
            "injection_detected": extracted.injection_detected,
            "requires_human_review": extracted.requires_human_review,
        },
    )
    db.flush()
    attachment_id = str(attachment.id)
    message_id = str(msg.id)
    db.commit()

    return {
        "attachment_id": attachment_id,
        "message_id": message_id,
        "filename": parsed.filename,
        "content_type": parsed.content_type,
        "byte_size": parsed.byte_size,
        "file_sha256": parsed.file_sha256,
        "evidence_segments": evidence_map,
        "extraction": extracted_payload,
    }


def list_conversation_attachments(
    db: Session,
    *,
    organization_id: UUID,
    conversation_id: UUID,
) -> list[dict]:
    conv = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == organization_id,
        )
    )
    if conv is None:
        raise NotFoundError("Conversation not found.")

    rows = list(
        db.scalars(
            select(OfferAttachment)
            .where(
                OfferAttachment.organization_id == organization_id,
                OfferAttachment.conversation_id == conversation_id,
            )
            .order_by(OfferAttachment.created_at.desc())
        ).all()
    )
    return [
        {
            "attachment_id": str(r.id),
            "conversation_id": str(r.conversation_id),
            "message_id": str(r.message_id) if r.message_id else None,
            "filename": r.filename,
            "content_type": r.content_type,
            "byte_size": r.byte_size,
            "file_sha256": r.file_sha256,
            "evidence_segments": r.evidence_map_json,
            "extraction": r.extraction_result_json,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]
