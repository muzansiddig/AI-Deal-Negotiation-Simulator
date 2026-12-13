"""Nexa Negotiation Engine v2 — pure deterministic multi-issue negotiation core.

The LLM is NEVER inside the decision loop: this package decides (offer / accept / walk),
models opponent preferences & reservation via frequency + Bayesian updating, seeks
Pareto-efficient logrolling bids, enforces BATNA guardrails, and produces post-session debriefs.
"""

from .agents import (
    ALL_AGENTS,
    Action,
    BaseAgent,
    BoulwareAgent,
    ConcederAgent,
    Ctx,
    HardlinerAgent,
    LinearAgent,
    NexaAgent,
    RandomAgent,
    TimeAgent,
    TitForTatAgent,
)
from .analysis import debrief
from .domain import (
    ISSUE_LIBRARY,
    Bid,
    Domain,
    Issue,
    Profile,
    Scenario,
    joint_points,
    make_scenario,
    nash_point,
    pareto_distance,
    pareto_frontier,
)
from .guardrails import GuardrailViolation, check_action, detect_injection, leaks_private
from .opponent import OpponentModel
from .protocol import Result, Session, negotiate
from .render import Renderer, TemplateRenderer, build_llm_prompt

__all__ = [
    "ALL_AGENTS",
    "Action",
    "BaseAgent",
    "Bid",
    "BoulwareAgent",
    "ConcederAgent",
    "Ctx",
    "Domain",
    "GuardrailViolation",
    "HardlinerAgent",
    "ISSUE_LIBRARY",
    "Issue",
    "LinearAgent",
    "NexaAgent",
    "OpponentModel",
    "Profile",
    "RandomAgent",
    "Renderer",
    "Result",
    "Scenario",
    "Session",
    "TemplateRenderer",
    "TimeAgent",
    "TitForTatAgent",
    "build_llm_prompt",
    "check_action",
    "debrief",
    "detect_injection",
    "joint_points",
    "leaks_private",
    "make_scenario",
    "nash_point",
    "negotiate",
    "pareto_distance",
    "pareto_frontier",
]
