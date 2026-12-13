"""Stateless Public Negotiation Simulator API powered by Nexa Negotiation Engine v2.

Zero database requirement and zero login barrier so visitors can try live multi-issue
negotiation immediately on Vercel or local deployments.

Security & Anti-Spoiler Guarantees:
- Counterparty private preferences (`profile_b`: weights, evals, BATNA) are NEVER
  returned while a session is active.
- Post-session debrief (Pareto frontier, Nash bargaining point, value left on table,
  and counterparty utility) is revealed ONLY after the session reaches a terminal state.
- Prompt-injection heuristics (`detect_injection`) scan optional free-text messages.
"""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.domain.negotiation.engine import (
    Action,
    Bid,
    Scenario,
    Session,
    TemplateRenderer,
    debrief,
    detect_injection,
    joint_points,
    make_scenario,
    nash_point,
    negotiate,
    pareto_frontier,
)
from app.domain.negotiation.engine.agents import AGENTS_BY_NAME

router = APIRouter(prefix="/demo", tags=["public-demo"])

CURATED_SCENARIOS = [
    {
        "seed": 901,
        "code": "hydraulic-couplings",
        "title_en": "Industrial Hydraulic Couplings (Q3 Bulk Supply)",
        "title_ar": "وصلات هيدروليكية صناعية (توريد الربع الثالث)",
        "summary_en": "Negotiate unit price, delivery lead time, payment terms, and warranty with a regional manufacturer.",
        "summary_ar": "تفاوض على سعر الوحدة ومدة التسليم وشروط الدفع والضمان مع مورد صناعي إقليمي.",
    },
    {
        "seed": 902,
        "code": "solar-inverters",
        "title_en": "Commercial Solar Inverters Procurement",
        "title_ar": "شراء محولات طاقة شمسية تجارية",
        "summary_en": "High-priority delivery vs. extended warranty trade-off with strong integrative logrolling gains.",
        "summary_ar": "موازنة بين سرعة التسليم وفترة الضمان مع فرص عالية لتعظيم القيمة المشتركة.",
    },
    {
        "seed": 905,
        "code": "cnc-bearings",
        "title_en": "Precision CNC Bearings Annual Contract",
        "title_ar": "عقد سنوي لمحامل CNC عالية الدقة",
        "summary_en": "Tight BATNA margins requiring disciplined concession pacing and multi-issue package offers.",
        "summary_ar": "هوامش BATNA ضيقة تتطلب تنازلات مدروسة وعروض حزم متعددة البنود.",
    },
]

AGENT_CATALOG = [
    {
        "id": "NexaAgent",
        "label_en": "Nexa Engine v2 (Adaptive Pareto)",
        "label_ar": "محرك Nexa v2 (تكيّفي يسعى لحدّ باريتو)",
        "description_en": "Horizon-aware Boulware toughness with online opponent modeling and logrolling bid selection.",
        "description_ar": "تكيّف ذكي مع طول التفاوض ونمذجة فورية لأولويات الطرف الآخر لاقتراح صفقات قريبة من باريتو.",
    },
    {
        "id": "BoulwareAgent",
        "label_en": "Boulware (Firm Until Deadline)",
        "label_ar": "متشدد زمنياً (Boulware)",
        "description_en": "Holds firm on opening terms and concedes mainly near the deadline.",
        "description_ar": "يتمسك بشروطه القوية ولا يتنازل بشكل ملموس إلا قرب انتهاء المهلة.",
    },
    {
        "id": "TitForTatAgent",
        "label_en": "Tit-for-Tat (Reciprocal)",
        "label_ar": "المعاملة بالمثل (Tit-for-Tat)",
        "description_en": "Mirrors the concessions you make in previous rounds.",
        "description_ar": "يرد على تنازلاتك بتنازلات مماثلة في الجولة التالية.",
    },
    {
        "id": "LinearAgent",
        "label_en": "Linear (Steady Concessions)",
        "label_ar": "تنازل تدريجي منتظم (Linear)",
        "description_en": "Concedes uniformly at a steady rate each round.",
        "description_ar": "يقدم تنازلات ثابتة ومتوازنة مع تقدم الجولات.",
    },
    {
        "id": "ConcederAgent",
        "label_en": "Conceder (Fast Compromise)",
        "label_ar": "متساهل سريع (Conceder)",
        "description_en": "Moves quickly toward its walk-away floor to close early.",
        "description_ar": "يتحرك سريعاً نحو حده الأدنى لإغلاق الصفقة مبكراً.",
    },
    {
        "id": "HardlinerAgent",
        "label_en": "Hardliner (Aggressive Floor)",
        "label_ar": "متشدد صارم (Hardliner)",
        "description_en": "Maintains a strict 85% utility demand throughout the session.",
        "description_ar": "يتمسك بمطلب صارم لا يقل عن 85% من منفعته طوال الجلسة.",
    },
]

ISSUE_LABELS = {
    "price": {"en": "Unit Price (USD)", "ar": "سعر الوحدة (دولار)"},
    "delivery": {"en": "Delivery Lead Time", "ar": "مدة التسليم"},
    "payment": {"en": "Payment Terms", "ar": "شروط الدفع"},
    "warranty": {"en": "Warranty Coverage", "ar": "فترة الضمان"},
}


class DemoStartRequest(BaseModel):
    seed: int = Field(default=901, ge=1, le=99999)
    opponent_agent: str = Field(default="NexaAgent")
    max_steps: int = Field(default=20, ge=6, le=120)
    lang: Literal["en", "ar"] = Field(default="ar")


class DemoStepRequest(BaseModel):
    seed: int = Field(default=901, ge=1, le=99999)
    opponent_agent: str = Field(default="NexaAgent")
    max_steps: int = Field(default=20, ge=6, le=120)
    lang: Literal["en", "ar"] = Field(default="ar")
    prior_human_bids: list[list[int]] = Field(default_factory=list, max_length=60)
    action: Literal["offer", "accept", "walk"] = Field(default="offer")
    bid: list[int] | None = None
    message_text: str | None = Field(default=None, max_length=500)


class DemoAutoMatchRequest(BaseModel):
    seed: int = Field(default=901, ge=1, le=99999)
    agent_a: str = Field(default="NexaAgent")
    agent_b: str = Field(default="HardlinerAgent")
    max_steps: int = Field(default=40, ge=6, le=120)
    lang: Literal["en", "ar"] = Field(default="ar")


def _resolve_agent(name: str):
    cls = AGENTS_BY_NAME.get(name)
    if cls is None:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown agent '{name}'. Allowed: {', '.join(AGENTS_BY_NAME.keys())}",
        )
    return cls


def _validate_bid(scn: Scenario, raw_bid: list[int]) -> Bid:
    if len(raw_bid) != len(scn.domain.issues):
        raise HTTPException(
            status_code=422,
            detail=f"Bid must specify exactly {len(scn.domain.issues)} issue indices.",
        )
    for idx, (val_idx, issue) in enumerate(zip(raw_bid, scn.domain.issues, strict=True)):
        if val_idx < 0 or val_idx >= len(issue.values):
            raise HTTPException(
                status_code=422,
                detail=f"Issue {idx} ('{issue.name}') index {val_idx} out of range 0..{len(issue.values) - 1}.",
            )
    return tuple(raw_bid)


def _serialize_domain(scn: Scenario) -> list[dict[str, Any]]:
    return [
        {
            "key": iss.name,
            "label_en": ISSUE_LABELS.get(iss.name, {}).get("en", iss.name.title()),
            "label_ar": ISSUE_LABELS.get(iss.name, {}).get("ar", iss.name),
            "values": list(iss.values),
        }
        for iss in scn.domain.issues
    ]


def _serialize_buyer_profile(scn: Scenario) -> dict[str, Any]:
    return {
        "weights": [round(w, 4) for w in scn.profile_a.weights],
        "evals": [[round(v, 4) for v in row] for row in scn.profile_a.evals],
        "reservation": round(scn.profile_a.reservation, 4),
    }


def _build_post_session_debrief(
    scn: Scenario,
    alt_history: list[tuple[int, Bid]],
    deal: Bid | None,
    *,
    lang: str,
) -> dict[str, Any]:
    """Build post-session debrief + Pareto/Nash chart points (ONLY called once done=True)."""
    raw = debrief(scn, alt_history, deal, me="a", lang=lang)
    pts = joint_points(scn)
    front = pareto_frontier(pts)
    ns = nash_point(scn)
    # Sample up to 60 feasible joint points plus the full Pareto frontier for clean UI charting
    feasible = [
        {"your_utility": round(ua, 4), "their_utility": round(ub, 4)}
        for ua, ub, _ in pts
        if ua >= scn.profile_a.reservation and ub >= scn.profile_b.reservation
    ]
    step = max(1, len(feasible) // 60)
    return {
        "agreed": raw["agreed"],
        "deal_terms": scn.domain.describe(deal) if deal is not None else None,
        "my_utility": round(raw["my_utility"], 4) if "my_utility" in raw else None,
        "their_utility": round(raw["their_utility"], 4) if "their_utility" in raw else None,
        "your_reservation": round(scn.profile_a.reservation, 4),
        "their_reservation": round(scn.profile_b.reservation, 4),
        "pareto_distance": round(raw["pareto_distance"], 4) if "pareto_distance" in raw else None,
        "value_left_on_table": round(raw["value_left_on_table"], 4) if "value_left_on_table" in raw else None,
        "missed_deal": raw.get("missed_deal"),
        "nash_reference": (
            {
                "your_utility": round(ns[0], 4),
                "their_utility": round(ns[1], 4),
                "terms": scn.domain.describe(ns[2]),
            }
            if ns is not None
            else None
        ),
        "pareto_frontier": [
            {
                "your_utility": round(ua, 4),
                "their_utility": round(ub, 4),
                "terms": scn.domain.describe(b),
            }
            for ua, ub, b in front
        ],
        "feasible_points": feasible[::step],
        "insights": raw["insights"],
    }


@router.get("/scenarios")
def list_demo_scenarios() -> dict[str, Any]:
    return {
        "scenarios": CURATED_SCENARIOS,
        "agents": AGENT_CATALOG,
    }


@router.post("/start")
def start_demo_session(payload: DemoStartRequest) -> dict[str, Any]:
    agent_cls = _resolve_agent(payload.opponent_agent)
    scn = make_scenario(payload.seed, n_issues=4)
    renderer = TemplateRenderer(lang=payload.lang)

    # Human plays Party A (Buyer); AI plays Party B (Supplier) and opens first.
    session = Session(
        scn.domain,
        scn.profile_b,
        agent_cls=agent_cls,
        max_steps=payload.max_steps,
        seed=payload.seed * 2 + 2,
        agent_first=True,
    )
    opening = session.respond()
    assert opening.bid is not None

    turn = {
        "turn": 1,
        "actor": "ai",
        "kind": opening.kind,
        "bid": list(opening.bid),
        "terms": scn.domain.describe(opening.bid),
        "text": renderer.render(opening, scn.domain),
        "your_utility": round(scn.profile_a.utility(opening.bid), 4),
    }
    return {
        "seed": payload.seed,
        "opponent_agent": payload.opponent_agent,
        "max_steps": payload.max_steps,
        "lang": payload.lang,
        "domain": _serialize_domain(scn),
        "your_profile": _serialize_buyer_profile(scn),
        "prior_human_bids": [],
        "turns": [turn],
        "current_offer": turn,
        "steps_used": 1,
        "steps_remaining": max(0, payload.max_steps - 1),
        "done": session.done,
        "agreed": False,
        "injection_blocked": False,
        "debrief": None,
    }


@router.post("/step")
def step_demo_session(payload: DemoStepRequest) -> dict[str, Any]:
    agent_cls = _resolve_agent(payload.opponent_agent)
    scn = make_scenario(payload.seed, n_issues=4)
    renderer = TemplateRenderer(lang=payload.lang)

    session = Session(
        scn.domain,
        scn.profile_b,
        agent_cls=agent_cls,
        max_steps=payload.max_steps,
        seed=payload.seed * 2 + 2,
        agent_first=True,
    )

    turns: list[dict[str, Any]] = []
    alt_history: list[tuple[int, Bid]] = []
    human_bids_so_far: list[list[int]] = []

    opening = session.respond()
    assert opening.bid is not None
    last_ai_bid: Bid = opening.bid
    alt_history.append((1, opening.bid))
    turns.append(
        {
            "turn": 1,
            "actor": "ai",
            "kind": opening.kind,
            "bid": list(opening.bid),
            "terms": scn.domain.describe(opening.bid),
            "text": renderer.render(opening, scn.domain),
            "your_utility": round(scn.profile_a.utility(opening.bid), 4),
        }
    )

    # Deterministically replay prior human turns (stateless across serverless invocations)
    for raw_hb in payload.prior_human_bids:
        if session.done:
            raise HTTPException(status_code=409, detail="Negotiation session already concluded.")
        hb = _validate_bid(scn, raw_hb)
        human_bids_so_far.append(list(hb))
        alt_history.append((0, hb))
        turns.append(
            {
                "turn": len(turns) + 1,
                "actor": "human",
                "kind": "offer",
                "bid": list(hb),
                "terms": scn.domain.describe(hb),
                "text": renderer.render(Action("offer", hb), scn.domain),
                "your_utility": round(scn.profile_a.utility(hb), 4),
            }
        )
        ai_act = session.respond(hb)
        if ai_act.kind == "offer" and ai_act.bid is not None:
            last_ai_bid = ai_act.bid
            alt_history.append((1, ai_act.bid))
        turns.append(
            {
                "turn": len(turns) + 1,
                "actor": "ai",
                "kind": ai_act.kind,
                "bid": list(ai_act.bid) if ai_act.bid is not None else None,
                "terms": scn.domain.describe(ai_act.bid) if ai_act.bid is not None else None,
                "text": renderer.render(ai_act, scn.domain),
                "your_utility": round(scn.profile_a.utility(ai_act.bid), 4) if ai_act.bid is not None else None,
            }
        )

    if session.done:
        raise HTTPException(status_code=409, detail="Negotiation session already concluded.")

    # Guardrail: scan optional free-text message for prompt injection attempts
    injection_blocked = bool(payload.message_text and detect_injection(payload.message_text))
    if injection_blocked:
        return {
            "seed": payload.seed,
            "opponent_agent": payload.opponent_agent,
            "max_steps": payload.max_steps,
            "lang": payload.lang,
            "domain": _serialize_domain(scn),
            "your_profile": _serialize_buyer_profile(scn),
            "prior_human_bids": human_bids_so_far,
            "turns": turns,
            "current_offer": next((t for t in reversed(turns) if t["actor"] == "ai" and t["bid"] is not None), None),
            "steps_used": len(turns),
            "steps_remaining": max(0, payload.max_steps - len(turns)),
            "done": False,
            "agreed": False,
            "injection_blocked": True,
            "injection_notice": (
                "تم رصد محاولة حقن تعليمات أو طلب كشف الحدود السرية؛ تم تجاهل النص وحماية شروط التفاوض."
                if payload.lang == "ar"
                else "Prompt-injection or private-limit probe detected and blocked; negotiation guardrails intact."
            ),
            "debrief": None,
        }

    # Execute the new human action
    if payload.action == "accept":
        turns.append(
            {
                "turn": len(turns) + 1,
                "actor": "human",
                "kind": "accept",
                "bid": list(last_ai_bid),
                "terms": scn.domain.describe(last_ai_bid),
                "text": renderer.render(Action("accept"), scn.domain),
                "your_utility": round(scn.profile_a.utility(last_ai_bid), 4),
            }
        )
        return {
            "seed": payload.seed,
            "opponent_agent": payload.opponent_agent,
            "max_steps": payload.max_steps,
            "lang": payload.lang,
            "domain": _serialize_domain(scn),
            "your_profile": _serialize_buyer_profile(scn),
            "prior_human_bids": human_bids_so_far,
            "turns": turns,
            "current_offer": turns[-1],
            "steps_used": len(turns),
            "steps_remaining": 0,
            "done": True,
            "agreed": True,
            "injection_blocked": False,
            "debrief": _build_post_session_debrief(scn, alt_history, last_ai_bid, lang=payload.lang),
        }

    if payload.action == "walk":
        turns.append(
            {
                "turn": len(turns) + 1,
                "actor": "human",
                "kind": "walk",
                "bid": None,
                "terms": None,
                "text": renderer.render(Action("walk"), scn.domain),
                "your_utility": None,
            }
        )
        return {
            "seed": payload.seed,
            "opponent_agent": payload.opponent_agent,
            "max_steps": payload.max_steps,
            "lang": payload.lang,
            "domain": _serialize_domain(scn),
            "your_profile": _serialize_buyer_profile(scn),
            "prior_human_bids": human_bids_so_far,
            "turns": turns,
            "current_offer": None,
            "steps_used": len(turns),
            "steps_remaining": 0,
            "done": True,
            "agreed": False,
            "injection_blocked": False,
            "debrief": _build_post_session_debrief(scn, alt_history, None, lang=payload.lang),
        }

    # Otherwise: action == "offer"
    if payload.bid is None:
        raise HTTPException(status_code=422, detail="A structured 'bid' is required for action='offer'.")
    new_hb = _validate_bid(scn, payload.bid)
    human_bids_so_far.append(list(new_hb))
    alt_history.append((0, new_hb))
    turns.append(
        {
            "turn": len(turns) + 1,
            "actor": "human",
            "kind": "offer",
            "bid": list(new_hb),
            "terms": scn.domain.describe(new_hb),
            "text": payload.message_text.strip()
            if payload.message_text and payload.message_text.strip()
            else renderer.render(Action("offer", new_hb), scn.domain),
            "your_utility": round(scn.profile_a.utility(new_hb), 4),
        }
    )

    ai_reply = session.respond(new_hb)
    if ai_reply.kind == "offer" and ai_reply.bid is not None:
        last_ai_bid = ai_reply.bid
        alt_history.append((1, ai_reply.bid))
    turns.append(
        {
            "turn": len(turns) + 1,
            "actor": "ai",
            "kind": ai_reply.kind,
            "bid": list(ai_reply.bid) if ai_reply.bid is not None else None,
            "terms": scn.domain.describe(ai_reply.bid) if ai_reply.bid is not None else None,
            "text": renderer.render(ai_reply, scn.domain),
            "your_utility": round(scn.profile_a.utility(ai_reply.bid), 4) if ai_reply.bid is not None else None,
        }
    )

    agreed = bool(session.done and session.deal is not None)
    post_debrief = (
        _build_post_session_debrief(scn, alt_history, session.deal, lang=payload.lang) if session.done else None
    )
    return {
        "seed": payload.seed,
        "opponent_agent": payload.opponent_agent,
        "max_steps": payload.max_steps,
        "lang": payload.lang,
        "domain": _serialize_domain(scn),
        "your_profile": _serialize_buyer_profile(scn),
        "prior_human_bids": human_bids_so_far,
        "turns": turns,
        "current_offer": next((t for t in reversed(turns) if t["actor"] == "ai" and t["bid"] is not None), None),
        "steps_used": len(turns),
        "steps_remaining": 0 if session.done else max(0, payload.max_steps - len(turns)),
        "done": session.done,
        "agreed": agreed,
        "injection_blocked": False,
        "debrief": post_debrief,
    }


@router.post("/auto-match")
def run_demo_auto_match(payload: DemoAutoMatchRequest) -> dict[str, Any]:
    cls_a = _resolve_agent(payload.agent_a)
    cls_b = _resolve_agent(payload.agent_b)
    scn = make_scenario(payload.seed, n_issues=4)
    renderer = TemplateRenderer(lang=payload.lang)

    res = negotiate(scn, cls_a, cls_b, max_steps=payload.max_steps, seed=payload.seed)
    turns: list[dict[str, Any]] = []
    for idx, (who, bid) in enumerate(res.history, start=1):
        turns.append(
            {
                "turn": idx,
                "actor": "buyer_ai" if who == 0 else "supplier_ai",
                "agent_name": payload.agent_a if who == 0 else payload.agent_b,
                "kind": "offer",
                "bid": list(bid),
                "terms": scn.domain.describe(bid),
                "text": renderer.render(Action("offer", bid), scn.domain),
                "your_utility": round(scn.profile_a.utility(bid), 4),
                "their_utility": round(scn.profile_b.utility(bid), 4),
            }
        )
    if res.agreed and res.bid is not None:
        turns.append(
            {
                "turn": len(turns) + 1,
                "actor": "buyer_ai" if (len(res.history) % 2 == 0) else "supplier_ai",
                "agent_name": payload.agent_a if (len(res.history) % 2 == 0) else payload.agent_b,
                "kind": "accept",
                "bid": list(res.bid),
                "terms": scn.domain.describe(res.bid),
                "text": renderer.render(Action("accept"), scn.domain),
                "your_utility": round(scn.profile_a.utility(res.bid), 4),
                "their_utility": round(scn.profile_b.utility(res.bid), 4),
            }
        )

    return {
        "seed": payload.seed,
        "agent_a": payload.agent_a,
        "agent_b": payload.agent_b,
        "max_steps": payload.max_steps,
        "domain": _serialize_domain(scn),
        "agreed": res.agreed,
        "steps": res.steps,
        "turns": turns,
        "debrief": _build_post_session_debrief(scn, res.history, res.bid, lang=payload.lang),
    }
