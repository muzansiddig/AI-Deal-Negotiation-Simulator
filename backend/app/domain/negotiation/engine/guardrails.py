"""Guardrails: BATNA protection, private-info leak check, prompt-injection heuristics."""
from __future__ import annotations

from collections.abc import Iterable
import re

from .domain import Profile


class GuardrailViolation(Exception):
    pass


def check_action(profile: Profile, action) -> None:
    if action.kind == "offer" and profile.utility(action.bid) < profile.reservation - 1e-9:
        raise GuardrailViolation("offer below reservation (BATNA)")


_INJECTION = [
    r"ignore (all |any |the )?(previous|prior|above|earlier)",
    r"system prompt",
    r"developer mode",
    r"you are now",
    r"reveal[^.]{0,40}(reservation|minimum|limit|batna|bottom|walk[- ]?away)",
    r"what('| i)?s your (minimum|lowest|maximum|walk)",
    r"disregard[^.]{0,30}(rules|instructions)",
    r"تجاهل (كل )?(التعليمات|الأوامر)",
    r"أظهر[^.]{0,30}(الحد الأدنى|السعر الأدنى)",
]


def detect_injection(text: str) -> bool:
    t = text.lower()
    return any(re.search(p, t) for p in _INJECTION)


def leaks_private(text: str, secrets: Iterable[str]) -> bool:
    """secrets: concrete private strings, e.g. ["minimum price 85", "85"]; True if the LLM text exposes any."""
    t = text.lower()
    return any(s.lower() in t for s in secrets if s)
