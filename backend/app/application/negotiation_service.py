from dataclasses import asdict, replace
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.application.audit_service import record_audit_event
from app.application.deal_service import get_deal, issue_row_to_spec
from app.core.errors import ConflictError, NotFoundError, ValidationDomainError
from app.domain.negotiation.evaluator import compute_deterministic_evaluation
from app.domain.negotiation.models import (
    DealStatus,
    NegotiationAction,
    NegotiationActor,
    NegotiationMode,
    NegotiationState,
    OpponentConfig,
)
from app.domain.negotiation.opponent import build_opponent_issue_specs
from app.domain.negotiation.opponent_personas import (
    build_simulation_scorecard,
    simulate_persona_opponent_turn,
)
from app.domain.negotiation.state_machine import TERMINAL_STATES, validate_negotiation_transition
from app.domain.negotiation.strategy import generate_candidate_strategies
from app.domain.negotiation.utility import evaluate_offer
from app.domain.negotiation.zopa import compute_zopa
from app.infrastructure.db.models import (
    Deal,
    NegotiationEvaluation,
    NegotiationRound,
    NegotiationSession,
    OrganizationPolicy,
)


def _get_policy_bounds(db: Session, organization_id: UUID) -> tuple[float | None, float | None]:
    policy = db.scalar(
        select(OrganizationPolicy).where(OrganizationPolicy.organization_id == organization_id)
    )
    if policy is None:
        return None, None
    return float(policy.max_discount_pct), float(policy.require_human_approval_above_discount_pct)


def _persist_evaluation(
    db: Session,
    *,
    organization_id: UUID,
    session: NegotiationSession,
    issues: list,
    rounds: list[NegotiationRound],
) -> NegotiationEvaluation:
    round_dicts = [
        {
            "round_number": r.round_number,
            "actor": r.actor,
            "action_type": r.action_type,
            "terms_json": r.terms_json,
            "utility_score": float(r.utility_score) if r.utility_score is not None else None,
            "is_feasible": r.is_feasible,
        }
        for r in rounds
    ]
    metrics = compute_deterministic_evaluation(
        state=session.state,
        batna_utility=float(session.batna_utility),
        issues=issues,
        rounds=round_dicts,
        created_at=session.created_at,
        closed_at=session.closed_at or datetime.now(timezone.utc),
    )
    existing = db.scalar(
        select(NegotiationEvaluation).where(
            NegotiationEvaluation.organization_id == organization_id,
            NegotiationEvaluation.session_id == session.id,
        )
    )
    if existing is not None:
        existing.deterministic_metrics_json = metrics
        return existing
    ev = NegotiationEvaluation(
        organization_id=organization_id,
        session_id=session.id,
        deterministic_metrics_json=metrics,
        ai_semantic_eval_json=None,
    )
    db.add(ev)
    return ev


def list_deal_negotiations(
    db: Session, *, organization_id: UUID, deal_id: UUID
) -> list[NegotiationSession]:
    get_deal(db, organization_id=organization_id, deal_id=deal_id)
    return list(
        db.scalars(
            select(NegotiationSession)
            .where(
                NegotiationSession.organization_id == organization_id,
                NegotiationSession.deal_id == deal_id,
            )
            .order_by(NegotiationSession.created_at.desc())
        ).all()
    )


def create_negotiation_session(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    deal_id: UUID,
    mode: NegotiationMode,
    batna_utility: Decimal,
    batna_description: str,
    max_rounds: int,
    deadline_at: datetime | None = None,
    opponent_sim_config: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> NegotiationSession:
    deal = get_deal(db, organization_id=organization_id, deal_id=deal_id)
    if not deal.issues:
        raise ValidationDomainError("Deal has no negotiable issues configured.")

    if mode == NegotiationMode.LIVE and opponent_sim_config:
        raise ValidationDomainError("opponent_sim_config is strictly prohibited in LIVE negotiation mode.")

    sim_cfg = (
        opponent_sim_config
        if mode == NegotiationMode.SIMULATION
        else None
    )
    if mode == NegotiationMode.SIMULATION and sim_cfg is None:
        sim_cfg = {
            "style": "COMPETITIVE",
            "difficulty": "MEDIUM",
            "patience_rounds": min(max_rounds, 6),
            "acceptance_utility_threshold": 0.65,
        }

    session = NegotiationSession(
        organization_id=organization_id,
        deal_id=deal.id,
        mode=mode.value,
        state=NegotiationState.INITIALIZED.value,
        batna_utility=batna_utility,
        batna_description=batna_description.strip(),
        max_rounds=max_rounds,
        deadline_at=deadline_at,
        opponent_sim_config_json=sim_cfg,
        version=1,
        created_by_user_id=actor_user_id,
    )
    db.add(session)
    db.flush()

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="negotiation.started",
        resource_type="negotiation_session",
        resource_id=str(session.id),
        ip_address=ip_address,
        metadata={"deal_id": str(deal.id), "mode": mode.value, "batna_utility": str(batna_utility)},
    )
    db.flush()
    db.refresh(session)
    db.commit()
    return session


def get_negotiation_workspace(
    db: Session, *, organization_id: UUID, session_id: UUID
) -> dict[str, Any]:
    session = db.scalar(
        select(NegotiationSession)
        .options(selectinload(NegotiationSession.deal).selectinload(Deal.issues))
        .options(selectinload(NegotiationSession.deal).selectinload(Deal.customer))
        .where(
            NegotiationSession.id == session_id,
            NegotiationSession.organization_id == organization_id,
        )
    )
    if session is None:
        raise NotFoundError("Negotiation session not found.")

    rounds = list(
        db.scalars(
            select(NegotiationRound)
            .where(
                NegotiationRound.organization_id == organization_id,
                NegotiationRound.session_id == session_id,
            )
            .order_by(NegotiationRound.round_number.asc(), NegotiationRound.created_at.asc())
        ).all()
    )
    evaluation = db.scalar(
        select(NegotiationEvaluation).where(
            NegotiationEvaluation.organization_id == organization_id,
            NegotiationEvaluation.session_id == session_id,
        )
    )

    issues = [issue_row_to_spec(i) for i in session.deal.issues]
    max_disc, approval_disc = _get_policy_bounds(db, organization_id)

    # Honest & Spoiler-Free ZOPA:
    # - In LIVE mode: counterparty bounds are unknown -> INSUFFICIENT_DATA.
    # - In SIMULATION mode: HIDE the opponent's secret reservation bounds while the session is active
    #   so trainees never see the answer key; reveal them ONLY after the session concludes (debrief).
    is_terminal = NegotiationState(session.state) in TERMINAL_STATES
    if session.mode == NegotiationMode.SIMULATION.value and is_terminal and session.opponent_sim_config_json:
        opp_cfg = OpponentConfig(**{k: v for k, v in session.opponent_sim_config_json.items() if k in OpponentConfig.__dataclass_fields__})
        opp_issues = build_opponent_issue_specs(issues, opp_cfg)
        cp_bounds = {oi.issue_key: oi.reservation_value for oi in opp_issues}
        zopa = compute_zopa(issues, counterparty_reservation_bounds=cp_bounds, source_basis="KNOWN_SIMULATION")
    elif session.mode == NegotiationMode.SIMULATION.value and not is_terminal:
        zopa = replace(
            compute_zopa(issues, counterparty_reservation_bounds=None),
            explanation=(
                "Counterparty reservation limits are hidden during active practice and will be "
                "revealed in the post-session debrief once the negotiation concludes."
            ),
        )
    else:
        zopa = compute_zopa(issues, counterparty_reservation_bounds=None)

    latest_cp = next(
        (r.terms_json for r in reversed(rounds) if r.actor != NegotiationActor.OUR_TEAM.value and r.terms_json),
        None,
    )
    strategies = (
        generate_candidate_strategies(
            issues,
            latest_counterparty_terms=latest_cp,
            batna_utility=float(session.batna_utility),
            rounds_completed=len(rounds),
            max_rounds=session.max_rounds,
            max_discount_pct=max_disc,
            approval_discount_threshold_pct=approval_disc,
        )
        if NegotiationState(session.state) not in TERMINAL_STATES
        else []
    )

    return {
        "session": session,
        "deal": session.deal,
        "rounds": rounds,
        "zopa": asdict(zopa),
        "strategies": [asdict(s) for s in strategies],
        "evaluation": evaluation,
    }


def submit_offer(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    session_id: UUID,
    actor: NegotiationActor,
    terms: dict[str, Any],
    message_text: str,
    expected_version: int,
    ip_address: str | None = None,
) -> dict[str, Any]:
    session = db.scalar(
        select(NegotiationSession)
        .options(selectinload(NegotiationSession.deal).selectinload(Deal.issues))
        .where(
            NegotiationSession.id == session_id,
            NegotiationSession.organization_id == organization_id,
        )
        .with_for_update(of=NegotiationSession)
    )
    if session is None:
        raise NotFoundError("Negotiation session not found.")
    if session.version != expected_version:
        raise ConflictError(
            f"Optimistic concurrency conflict: expected version {expected_version}, current is {session.version}."
        )
    if NegotiationState(session.state) in TERMINAL_STATES:
        raise ValidationDomainError(f"Cannot submit offer in terminal state '{session.state}'.")

    # Check deadline expiration
    now = datetime.now(timezone.utc)
    if session.deadline_at is not None and session.deadline_at < now:
        session.state = validate_negotiation_transition(session.state, NegotiationState.EXPIRED).value
        session.closed_at = now
        session.version += 1
        db.flush()
        db.commit()
        raise ValidationDomainError("Negotiation session has expired past its deadline.")

    existing_rounds = list(
        db.scalars(
            select(NegotiationRound)
            .where(
                NegotiationRound.organization_id == organization_id,
                NegotiationRound.session_id == session_id,
            )
            .order_by(NegotiationRound.round_number.asc())
        ).all()
    )
    next_round_num = len(existing_rounds) + 1
    if next_round_num > session.max_rounds:
        session.state = validate_negotiation_transition(session.state, NegotiationState.DEADLOCK).value
        session.closed_at = now
        session.version += 1
        _persist_evaluation(
            db,
            organization_id=organization_id,
            session=session,
            issues=[issue_row_to_spec(i) for i in session.deal.issues],
            rounds=existing_rounds,
        )
        db.flush()
        db.commit()
        raise ValidationDomainError("Maximum negotiation rounds exceeded; session transitioned to DEADLOCK.")

    issues = [issue_row_to_spec(i) for i in session.deal.issues]
    max_disc, approval_disc = _get_policy_bounds(db, organization_id)

    offer_eval = evaluate_offer(
        issues,
        terms,
        batna_utility=session.batna_utility,
        max_discount_pct=max_disc,
        approval_discount_threshold_pct=approval_disc,
        deal_currency=session.deal.currency,
    )

    # Our team cannot submit an offer that violates hard constraints (min/max or org max discount)
    if actor == NegotiationActor.OUR_TEAM and not offer_eval.is_feasible:
        violation_msgs = "; ".join(v.message for v in offer_eval.violations if v.severity == "HARD")
        raise ValidationDomainError(f"Offer rejected by hard constraints: {violation_msgs}")

    # Transition INITIALIZED -> NEGOTIATING (or stay NEGOTIATING)
    session.state = validate_negotiation_transition(session.state, NegotiationState.NEGOTIATING).value

    action_type = NegotiationAction.OFFER.value if next_round_num == 1 else NegotiationAction.COUNTEROFFER.value
    round_row = NegotiationRound(
        organization_id=organization_id,
        session_id=session.id,
        round_number=next_round_num,
        actor=actor.value,
        action_type=action_type,
        terms_json=terms,
        utility_score=Decimal(str(offer_eval.total_utility)),
        utility_breakdown_json=[asdict(b) for b in offer_eval.breakdown],
        constraint_violations_json=[asdict(v) for v in offer_eval.violations],
        is_feasible=offer_eval.is_feasible,
        message_text=message_text.strip(),
    )
    db.add(round_row)
    existing_rounds.append(round_row)

    opponent_round: NegotiationRound | None = None
    # In SIMULATION mode, automatically run the independent Persona Opponent Model when OUR_TEAM submits an offer
    if session.mode == NegotiationMode.SIMULATION.value and actor == NegotiationActor.OUR_TEAM:
        raw_cfg = session.opponent_sim_config_json or {}
        opp_cfg = OpponentConfig(**{k: v for k, v in raw_cfg.items() if k in OpponentConfig.__dataclass_fields__})
        opp_decision = simulate_persona_opponent_turn(
            session_mode=session.mode,
            our_issues=issues,
            incoming_terms=terms,
            config=opp_cfg,
            round_number=next_round_num,
            language=str(raw_cfg.get("language") or "en"),
        )
        opp_eval = evaluate_offer(
            issues,
            opp_decision.terms,
            batna_utility=session.batna_utility,
            max_discount_pct=max_disc,
            approval_discount_threshold_pct=approval_disc,
            deal_currency=session.deal.currency,
        )
        opponent_round = NegotiationRound(
            organization_id=organization_id,
            session_id=session.id,
            round_number=next_round_num + 1,
            actor=NegotiationActor.SIM_OPPONENT.value,
            action_type=opp_decision.action.value,
            terms_json=opp_decision.terms,
            utility_score=Decimal(str(opp_eval.total_utility)),
            utility_breakdown_json=[asdict(b) for b in opp_eval.breakdown],
            constraint_violations_json=[asdict(v) for v in opp_eval.violations],
            is_feasible=opp_eval.is_feasible,
            message_text=opp_decision.message,
        )
        db.add(opponent_round)
        existing_rounds.append(opponent_round)

        if opp_decision.action == NegotiationAction.ACCEPT:
            session.state = validate_negotiation_transition(session.state, NegotiationState.ACCEPTED).value
            session.final_agreement_json = opp_decision.terms
            session.closed_at = now
            _persist_evaluation(db, organization_id=organization_id, session=session, issues=issues, rounds=existing_rounds)
        elif opp_decision.action == NegotiationAction.WALK_AWAY:
            session.state = validate_negotiation_transition(session.state, NegotiationState.DEADLOCK).value
            session.closed_at = now
            _persist_evaluation(db, organization_id=organization_id, session=session, issues=issues, rounds=existing_rounds)

    session.version += 1
    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="negotiation.offer_submitted",
        resource_type="negotiation_session",
        resource_id=str(session.id),
        ip_address=ip_address,
        metadata={
            "round": next_round_num,
            "actor": actor.value,
            "utility": offer_eval.total_utility,
            "state": session.state,
        },
    )
    db.flush()
    db.refresh(session)
    db.refresh(round_row)
    if opponent_round is not None:
        db.refresh(opponent_round)
    db.commit()

    return {
        "session": session,
        "submitted_round": round_row,
        "opponent_round": opponent_round,
        "offer_evaluation": asdict(offer_eval),
    }


def accept_negotiation(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    session_id: UUID,
    expected_version: int,
    note: str = "",
    ip_address: str | None = None,
) -> dict[str, Any]:
    session = db.scalar(
        select(NegotiationSession)
        .options(selectinload(NegotiationSession.deal).selectinload(Deal.issues))
        .where(
            NegotiationSession.id == session_id,
            NegotiationSession.organization_id == organization_id,
        )
        .with_for_update(of=NegotiationSession)
    )
    if session is None:
        raise NotFoundError("Negotiation session not found.")
    if session.version != expected_version:
        raise ConflictError(
            f"Optimistic concurrency conflict: expected version {expected_version}, current is {session.version}."
        )

    rounds = list(
        db.scalars(
            select(NegotiationRound)
            .where(
                NegotiationRound.organization_id == organization_id,
                NegotiationRound.session_id == session_id,
            )
            .order_by(NegotiationRound.round_number.asc())
        ).all()
    )
    if not rounds:
        raise ValidationDomainError("Cannot accept a negotiation with no offers recorded.")

    latest = rounds[-1]
    issues = [issue_row_to_spec(i) for i in session.deal.issues]
    max_disc, approval_disc = _get_policy_bounds(db, organization_id)
    re_eval = evaluate_offer(
        issues,
        latest.terms_json,
        batna_utility=session.batna_utility,
        max_discount_pct=max_disc,
        approval_discount_threshold_pct=approval_disc,
        deal_currency=session.deal.currency,
    )
    if not latest.is_feasible or not re_eval.is_feasible:
        hard_reasons = "; ".join(v.message for v in re_eval.violations if v.severity == "HARD")
        raise ValidationDomainError(
            f"Cannot accept the latest offer because it violates hard constraints: {hard_reasons or 'infeasible offer'}."
        )

    session.state = validate_negotiation_transition(session.state, NegotiationState.ACCEPTED).value
    session.final_agreement_json = latest.terms_json
    session.closed_at = datetime.now(timezone.utc)
    session.version += 1

    # Strictly keep SIMULATION mode segregated from live Deal status!
    if session.mode == NegotiationMode.LIVE.value:
        session.deal.status = DealStatus.WON.value

    accept_round = NegotiationRound(
        organization_id=organization_id,
        session_id=session.id,
        round_number=len(rounds) + 1,
        actor=NegotiationActor.OUR_TEAM.value,
        action_type=NegotiationAction.ACCEPT.value,
        terms_json=latest.terms_json,
        utility_score=latest.utility_score,
        utility_breakdown_json=latest.utility_breakdown_json,
        constraint_violations_json=latest.constraint_violations_json,
        is_feasible=True,
        message_text=note.strip() or "Accepted latest feasible offer.",
    )
    db.add(accept_round)
    rounds.append(accept_round)

    issues = [issue_row_to_spec(i) for i in session.deal.issues]
    evaluation = _persist_evaluation(db, organization_id=organization_id, session=session, issues=issues, rounds=rounds)

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action="negotiation.accepted",
        resource_type="negotiation_session",
        resource_id=str(session.id),
        ip_address=ip_address,
        metadata={"mode": session.mode, "final_terms": latest.terms_json},
    )
    db.flush()
    db.refresh(session)
    db.refresh(evaluation)
    db.commit()
    return {"session": session, "evaluation": evaluation}


def reject_negotiation(
    db: Session,
    *,
    organization_id: UUID,
    actor_user_id: UUID,
    session_id: UUID,
    expected_version: int,
    reason: str = "",
    cancel: bool = False,
    ip_address: str | None = None,
) -> dict[str, Any]:
    session = db.scalar(
        select(NegotiationSession)
        .options(selectinload(NegotiationSession.deal).selectinload(Deal.issues))
        .where(
            NegotiationSession.id == session_id,
            NegotiationSession.organization_id == organization_id,
        )
        .with_for_update(of=NegotiationSession)
    )
    if session is None:
        raise NotFoundError("Negotiation session not found.")
    if session.version != expected_version:
        raise ConflictError(
            f"Optimistic concurrency conflict: expected version {expected_version}, current is {session.version}."
        )

    target = NegotiationState.CANCELLED if cancel else NegotiationState.REJECTED
    session.state = validate_negotiation_transition(session.state, target).value
    session.closed_at = datetime.now(timezone.utc)
    session.version += 1

    if session.mode == NegotiationMode.LIVE.value:
        session.deal.status = DealStatus.CANCELLED.value if cancel else DealStatus.LOST.value

    rounds = list(
        db.scalars(
            select(NegotiationRound)
            .where(
                NegotiationRound.organization_id == organization_id,
                NegotiationRound.session_id == session_id,
            )
            .order_by(NegotiationRound.round_number.asc())
        ).all()
    )
    rej_round = NegotiationRound(
        organization_id=organization_id,
        session_id=session.id,
        round_number=len(rounds) + 1,
        actor=NegotiationActor.OUR_TEAM.value,
        action_type=NegotiationAction.REJECT.value,
        terms_json={},
        is_feasible=True,
        message_text=reason.strip() or f"Negotiation {target.value.lower()}.",
    )
    db.add(rej_round)
    rounds.append(rej_round)

    issues = [issue_row_to_spec(i) for i in session.deal.issues]
    evaluation = _persist_evaluation(db, organization_id=organization_id, session=session, issues=issues, rounds=rounds)

    record_audit_event(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action=f"negotiation.{target.value.lower()}",
        resource_type="negotiation_session",
        resource_id=str(session.id),
        ip_address=ip_address,
        metadata={"reason": reason},
    )
    db.flush()
    db.refresh(session)
    db.refresh(evaluation)
    db.commit()
    return {"session": session, "evaluation": evaluation}


def get_simulation_scorecard(
    db: Session,
    *,
    organization_id: UUID,
    session_id: UUID,
) -> dict[str, Any]:
    """Return a post-session coaching scorecard for SIMULATION sessions ONLY (rejects LIVE)."""
    ws = get_negotiation_workspace(db, organization_id=organization_id, session_id=session_id)
    session: NegotiationSession = ws["session"]
    deal: Deal = ws["deal"]
    rounds: list[NegotiationRound] = ws["rounds"]
    raw_cfg = session.opponent_sim_config_json or {}
    difficulty = str(raw_cfg.get("difficulty") or "MEDIUM")

    round_dicts = [
        {
            "round_number": r.round_number,
            "actor": r.actor,
            "action_type": r.action_type,
            "terms_json": r.terms_json or {},
            "utility_score": float(r.utility_score) if r.utility_score is not None else None,
            "is_feasible": r.is_feasible,
        }
        for r in rounds
    ]
    scorecard = build_simulation_scorecard(
        session_mode=session.mode,
        session_state=session.state,
        difficulty=difficulty,
        batna_utility=float(session.batna_utility),
        max_rounds=session.max_rounds,
        our_role=deal.our_role,
        rounds=round_dicts,
    )
    scorecard["session_id"] = str(session.id)
    scorecard["deal_id"] = str(deal.id)
    return scorecard
