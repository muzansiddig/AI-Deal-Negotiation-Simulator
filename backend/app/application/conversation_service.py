from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.application.audit_service import record_audit_event
from app.core.errors import ConflictError, NotFoundError
from app.domain.conversations.state_machine import (
    ChannelProvider,
    ConversationPriority,
    ConversationStatus,
    InteractionType,
    validate_conversation_transition,
)
from app.infrastructure.db.models import (
    Conversation,
    ConversationEvent,
    Customer,
    Message,
    OrganizationMembership,
)


def list_conversations(
    db: Session,
    *,
    organization_id: UUID,
    status: ConversationStatus | None = None,
    priority: ConversationPriority | None = None,
    provider: ChannelProvider | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Conversation], int]:
    base = (
        select(Conversation)
        .options(selectinload(Conversation.customer))
        .where(Conversation.organization_id == organization_id)
    )
    count_q = select(func.count(Conversation.id)).where(Conversation.organization_id == organization_id)

    if status is not None:
        base = base.where(Conversation.status == status.value)
        count_q = count_q.where(Conversation.status == status.value)
    if priority is not None:
        base = base.where(Conversation.priority == priority.value)
        count_q = count_q.where(Conversation.priority == priority.value)
    if provider is not None:
        base = base.where(Conversation.provider == provider.value)
        count_q = count_q.where(Conversation.provider == provider.value)
    if search and search.strip():
        pat = f"%{search.strip()}%"
        base = base.join(Customer, Customer.id == Conversation.customer_id)
        count_q = count_q.join(Customer, Customer.id == Conversation.customer_id)
        cond = or_(Conversation.subject.ilike(pat), Customer.display_name.ilike(pat))
        base = base.where(cond)
        count_q = count_q.where(cond)

    total = db.scalar(count_q) or 0
    items = list(
        db.scalars(base.order_by(Conversation.last_message_at.desc()).offset(offset).limit(limit)).all()
    )
    return items, int(total)


def get_conversation_detail(
    db: Session, *, organization_id: UUID, conversation_id: UUID
) -> tuple[Conversation, list[Message], list[ConversationEvent]]:
    conv = db.scalar(
        select(Conversation)
        .options(selectinload(Conversation.customer))
        .where(Conversation.id == conversation_id, Conversation.organization_id == organization_id)
    )
    if conv is None:
        raise NotFoundError("Conversation not found.")

    messages = list(
        db.scalars(
            select(Message)
            .where(Message.organization_id == organization_id, Message.conversation_id == conversation_id)
            .order_by(Message.created_at.asc())
        ).all()
    )
    events = list(
        db.scalars(
            select(ConversationEvent)
            .where(
                ConversationEvent.organization_id == organization_id,
                ConversationEvent.conversation_id == conversation_id,
            )
            .order_by(ConversationEvent.created_at.desc())
        ).all()
    )
    return conv, messages, events


def create_conversation(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    customer_id: UUID,
    provider: ChannelProvider,
    interaction_type: InteractionType,
    subject: str,
    priority: ConversationPriority,
    initial_message: str | None = None,
    initial_sender_type: str = "CUSTOMER",
    tags: list[str] | None = None,
    ip_address: str | None = None,
) -> Conversation:
    customer = db.scalar(
        select(Customer).where(Customer.id == customer_id, Customer.organization_id == organization_id)
    )
    if customer is None:
        raise NotFoundError("Customer not found in this organization.")

    now = datetime.now(timezone.utc)
    conv = Conversation(
        organization_id=organization_id,
        customer_id=customer_id,
        provider=provider.value,
        interaction_type=interaction_type.value,
        subject=subject.strip(),
        status=ConversationStatus.OPEN.value,
        priority=priority.value,
        tags_json=tags or [],
        unread_count=1 if (initial_message and initial_sender_type == "CUSTOMER") else 0,
        version=1,
        last_message_at=now,
    )
    db.add(conv)
    db.flush()

    if initial_message and initial_message.strip():
        db.add(
            Message(
                organization_id=organization_id,
                conversation_id=conv.id,
                sender_type=initial_sender_type,
                sender_id=str(actor_user_id) if initial_sender_type != "CUSTOMER" else str(customer_id),
                message_type="TEXT",
                content=initial_message.strip(),
                delivery_status="RECEIVED" if initial_sender_type == "CUSTOMER" else "SENT",
            )
        )

    db.add(
        ConversationEvent(
            organization_id=organization_id,
            conversation_id=conv.id,
            actor_user_id=actor_user_id,
            event_type="CONVERSATION_CREATED",
            to_status=conv.status,
            metadata_json={"provider": provider.value, "interaction_type": interaction_type.value},
        )
    )

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="conversation.created",
        resource_type="conversation",
        resource_id=str(conv.id),
        ip_address=ip_address,
        metadata={"customer_id": str(customer_id), "provider": provider.value},
    )
    db.flush()
    loaded = db.scalar(
        select(Conversation)
        .options(selectinload(Conversation.customer))
        .where(Conversation.id == conv.id)
    )
    db.commit()
    return loaded


def post_message(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    conversation_id: UUID,
    content: str,
    sender_type: str = "HUMAN_AGENT",
    message_type: str = "TEXT",
    external_message_id: str | None = None,
    ip_address: str | None = None,
) -> tuple[Message, Conversation]:
    conv = db.scalar(
        select(Conversation)
        .options(selectinload(Conversation.customer))
        .where(Conversation.id == conversation_id, Conversation.organization_id == organization_id)
    )
    if conv is None:
        raise NotFoundError("Conversation not found.")

    if external_message_id:
        dup = db.scalar(
            select(Message).where(
                Message.organization_id == organization_id,
                Message.conversation_id == conversation_id,
                Message.external_message_id == external_message_id,
            )
        )
        if dup is not None:
            return dup, conv

    msg = Message(
        organization_id=organization_id,
        conversation_id=conversation_id,
        external_message_id=external_message_id,
        sender_type=sender_type,
        sender_id=str(actor_user_id) if sender_type == "HUMAN_AGENT" else str(conv.customer_id),
        message_type=message_type,
        content=content.strip(),
        delivery_status="RECEIVED" if sender_type == "CUSTOMER" else "SENT",
    )
    db.add(msg)

    now = datetime.now(timezone.utc)
    conv.last_message_at = now
    if message_type != "INTERNAL_NOTE":
        if sender_type == "CUSTOMER":
            conv.unread_count += 1
            if conv.status in (ConversationStatus.WAITING_FOR_CUSTOMER.value, ConversationStatus.RESOLVED.value):
                prev = conv.status
                conv.status = ConversationStatus.OPEN.value
                db.add(
                    ConversationEvent(
                        organization_id=organization_id,
                        conversation_id=conversation_id,
                        event_type="CUSTOMER_REPLIED_REOPEN",
                        from_status=prev,
                        to_status=conv.status,
                    )
                )
        elif sender_type == "HUMAN_AGENT":
            conv.unread_count = 0

    conv.version += 1

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="message.internal_note_added" if message_type == "INTERNAL_NOTE" else "message.sent",
        resource_type="conversation",
        resource_id=str(conversation_id),
        ip_address=ip_address,
        metadata={"sender_type": sender_type, "message_type": message_type},
    )
    db.flush()
    db.refresh(msg)
    db.refresh(conv)
    db.commit()
    return msg, conv


def transition_conversation_status(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    conversation_id: UUID,
    target_status: ConversationStatus,
    expected_version: int,
    reason: str | None = None,
    ip_address: str | None = None,
) -> Conversation:
    conv = db.scalar(
        select(Conversation)
        .options(selectinload(Conversation.customer))
        .where(Conversation.id == conversation_id, Conversation.organization_id == organization_id)
    )
    if conv is None:
        raise NotFoundError("Conversation not found.")
    if conv.version != expected_version:
        raise ConflictError(
            f"Optimistic concurrency conflict: expected version {expected_version}, current version is {conv.version}."
        )

    previous_status = conv.status
    validated = validate_conversation_transition(previous_status, target_status)
    conv.status = validated.value
    conv.version += 1

    db.add(
        ConversationEvent(
            organization_id=organization_id,
            conversation_id=conversation_id,
            actor_user_id=actor_user_id,
            event_type="STATUS_CHANGED",
            from_status=previous_status,
            to_status=validated.value,
            metadata_json={"reason": reason or ""},
        )
    )
    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="conversation.status_changed",
        resource_type="conversation",
        resource_id=str(conversation_id),
        ip_address=ip_address,
        metadata={"from": previous_status, "to": validated.value, "reason": reason or ""},
    )
    db.flush()
    db.refresh(conv)
    db.commit()
    return conv


def assign_conversation(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    conversation_id: UUID,
    assigned_user_id: UUID | None,
    ip_address: str | None = None,
) -> Conversation:
    conv = db.scalar(
        select(Conversation)
        .options(selectinload(Conversation.customer))
        .where(Conversation.id == conversation_id, Conversation.organization_id == organization_id)
    )
    if conv is None:
        raise NotFoundError("Conversation not found.")

    if assigned_user_id is not None:
        member = db.scalar(
            select(OrganizationMembership.id).where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.user_id == assigned_user_id,
            )
        )
        if member is None:
            raise NotFoundError("Assignee is not a member of this organization.")

    conv.assigned_user_id = assigned_user_id
    conv.version += 1
    db.add(
        ConversationEvent(
            organization_id=organization_id,
            conversation_id=conversation_id,
            actor_user_id=actor_user_id,
            event_type="ASSIGNED",
            metadata_json={"assigned_user_id": str(assigned_user_id) if assigned_user_id else None},
        )
    )
    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="conversation.assigned",
        resource_type="conversation",
        resource_id=str(conversation_id),
        ip_address=ip_address,
        metadata={"assigned_user_id": str(assigned_user_id) if assigned_user_id else None},
    )
    db.flush()
    db.refresh(conv)
    db.commit()
    return conv
