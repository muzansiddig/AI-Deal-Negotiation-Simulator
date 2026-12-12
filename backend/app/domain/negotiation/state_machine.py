from app.core.errors import ValidationDomainError
from app.domain.negotiation.models import NegotiationState

TERMINAL_STATES: frozenset[NegotiationState] = frozenset(
    {
        NegotiationState.ACCEPTED,
        NegotiationState.REJECTED,
        NegotiationState.DEADLOCK,
        NegotiationState.EXPIRED,
        NegotiationState.CANCELLED,
    }
)

ALLOWED_NEGOTIATION_TRANSITIONS: dict[NegotiationState, frozenset[NegotiationState]] = {
    NegotiationState.CREATED: frozenset(
        {
            NegotiationState.INITIALIZED,
            NegotiationState.CANCELLED,
        }
    ),
    NegotiationState.INITIALIZED: frozenset(
        {
            NegotiationState.NEGOTIATING,
            NegotiationState.EXPIRED,
            NegotiationState.CANCELLED,
        }
    ),
    NegotiationState.NEGOTIATING: frozenset(
        {
            NegotiationState.NEGOTIATING,
            NegotiationState.ACCEPTED,
            NegotiationState.REJECTED,
            NegotiationState.DEADLOCK,
            NegotiationState.EXPIRED,
            NegotiationState.CANCELLED,
        }
    ),
    NegotiationState.ACCEPTED: frozenset(),
    NegotiationState.REJECTED: frozenset(),
    NegotiationState.DEADLOCK: frozenset(),
    NegotiationState.EXPIRED: frozenset(),
    NegotiationState.CANCELLED: frozenset(),
}


def validate_negotiation_transition(
    current: NegotiationState | str,
    target: NegotiationState | str,
) -> NegotiationState:
    cur = NegotiationState(current)
    tgt = NegotiationState(target)
    allowed = ALLOWED_NEGOTIATION_TRANSITIONS[cur]
    if tgt not in allowed:
        allowed_names = ", ".join(sorted(s.value for s in allowed)) or "NONE (terminal state)"
        raise ValidationDomainError(
            f"Invalid negotiation state transition: {cur.value} -> {tgt.value}. Allowed: {allowed_names}."
        )
    return tgt
