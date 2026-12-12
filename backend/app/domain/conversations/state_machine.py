from enum import StrEnum

from app.core.errors import ValidationDomainError


class ConversationStatus(StrEnum):
    OPEN = "OPEN"
    PENDING = "PENDING"
    WAITING_FOR_CUSTOMER = "WAITING_FOR_CUSTOMER"
    WAITING_FOR_HUMAN = "WAITING_FOR_HUMAN"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"


class ConversationPriority(StrEnum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    URGENT = "URGENT"


class InteractionType(StrEnum):
    PRIVATE_MESSAGE = "PRIVATE_MESSAGE"
    PUBLIC_COMMENT = "PUBLIC_COMMENT"


class ChannelProvider(StrEnum):
    TELEGRAM = "TELEGRAM"
    WHATSAPP = "WHATSAPP"
    INSTAGRAM = "INSTAGRAM"
    WEB = "WEB"
    EMAIL = "EMAIL"


ALLOWED_TRANSITIONS: dict[ConversationStatus, frozenset[ConversationStatus]] = {
    ConversationStatus.OPEN: frozenset(
        {
            ConversationStatus.PENDING,
            ConversationStatus.WAITING_FOR_CUSTOMER,
            ConversationStatus.WAITING_FOR_HUMAN,
            ConversationStatus.RESOLVED,
            ConversationStatus.CLOSED,
        }
    ),
    ConversationStatus.PENDING: frozenset(
        {
            ConversationStatus.OPEN,
            ConversationStatus.WAITING_FOR_CUSTOMER,
            ConversationStatus.WAITING_FOR_HUMAN,
            ConversationStatus.RESOLVED,
            ConversationStatus.CLOSED,
        }
    ),
    ConversationStatus.WAITING_FOR_CUSTOMER: frozenset(
        {
            ConversationStatus.OPEN,
            ConversationStatus.WAITING_FOR_HUMAN,
            ConversationStatus.RESOLVED,
            ConversationStatus.CLOSED,
        }
    ),
    ConversationStatus.WAITING_FOR_HUMAN: frozenset(
        {
            ConversationStatus.OPEN,
            ConversationStatus.WAITING_FOR_CUSTOMER,
            ConversationStatus.RESOLVED,
            ConversationStatus.CLOSED,
        }
    ),
    ConversationStatus.RESOLVED: frozenset(
        {
            ConversationStatus.OPEN,
            ConversationStatus.CLOSED,
        }
    ),
    ConversationStatus.CLOSED: frozenset(
        {
            ConversationStatus.OPEN,
        }
    ),
}


def validate_conversation_transition(
    current: ConversationStatus | str,
    target: ConversationStatus | str,
) -> ConversationStatus:
    cur_status = ConversationStatus(current)
    tgt_status = ConversationStatus(target)
    if cur_status == tgt_status:
        return tgt_status
    allowed = ALLOWED_TRANSITIONS[cur_status]
    if tgt_status not in allowed:
        allowed_list = ", ".join(sorted(s.value for s in allowed))
        raise ValidationDomainError(
            f"Invalid conversation status transition: {cur_status.value} -> {tgt_status.value}. "
            f"Allowed targets: {allowed_list}."
        )
    return tgt_status
