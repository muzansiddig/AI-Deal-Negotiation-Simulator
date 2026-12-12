from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.infrastructure.db.models import (
    AiUsageLog,
    ApprovalRequest,
    ConnectedAccount,
    Conversation,
    Customer,
    Deal,
    Lead,
    Message,
    NegotiationEvaluation,
    NegotiationRound,
    NegotiationSession,
    WebhookEvent,
)


def get_analytics_overview(
    db: Session,
    *,
    organization_id: UUID,
    days: int = 30,
    provider: str | None = None,
) -> dict[str, Any]:
    """Compute strictly persisted analytics from RLS-scoped PostgreSQL tables. Zero fabricated metrics."""
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)

    # 1. Communication Metrics
    conv_filter = [Conversation.organization_id == organization_id, Conversation.created_at >= since]
    if provider:
        conv_filter.append(Conversation.provider == provider.upper())

    conv_status_rows = db.execute(
        select(Conversation.status, func.count(Conversation.id))
        .where(*conv_filter)
        .group_by(Conversation.status)
    ).all()
    conversations_by_status = {row[0]: int(row[1]) for row in conv_status_rows}
    total_conversations = sum(conversations_by_status.values())

    conv_provider_rows = db.execute(
        select(Conversation.provider, func.count(Conversation.id))
        .where(*conv_filter)
        .group_by(Conversation.provider)
    ).all()
    conversations_by_provider = {row[0]: int(row[1]) for row in conv_provider_rows}

    msg_filter = [Message.organization_id == organization_id, Message.created_at >= since]
    msg_rows = db.execute(
        select(Message.sender_type, func.count(Message.id))
        .where(*msg_filter)
        .group_by(Message.sender_type)
    ).all()
    messages_by_sender = {row[0]: int(row[1]) for row in msg_rows}
    total_messages = sum(messages_by_sender.values())

    webhook_rows = db.execute(
        select(WebhookEvent.status, func.count(WebhookEvent.id))
        .where(WebhookEvent.organization_id == organization_id, WebhookEvent.received_at >= since)
        .group_by(WebhookEvent.status)
    ).all()
    webhook_events_by_status = {row[0]: int(row[1]) for row in webhook_rows}

    # 2. CRM & Leads Metrics
    total_customers = int(
        db.scalar(select(func.count(Customer.id)).where(Customer.organization_id == organization_id)) or 0
    )
    lead_status_rows = db.execute(
        select(Lead.status, func.count(Lead.id))
        .where(Lead.organization_id == organization_id, Lead.created_at >= since)
        .group_by(Lead.status)
    ).all()
    leads_by_status = {row[0]: int(row[1]) for row in lead_status_rows}
    total_leads = sum(leads_by_status.values())
    avg_lead_score_raw = db.scalar(
        select(func.avg(Lead.qualification_score)).where(
            Lead.organization_id == organization_id, Lead.created_at >= since
        )
    )
    avg_lead_score = round(float(avg_lead_score_raw), 2) if avg_lead_score_raw is not None else None
    total_pipeline_value = db.scalar(
        select(func.coalesce(func.sum(Lead.estimated_value), Decimal("0.00"))).where(
            Lead.organization_id == organization_id, Lead.created_at >= since
        )
    )

    # 3. Negotiation Intelligence Metrics (strictly segregated LIVE vs SIMULATION)
    total_deals = int(
        db.scalar(
            select(func.count(Deal.id)).where(Deal.organization_id == organization_id, Deal.created_at >= since)
        )
        or 0
    )
    session_mode_rows = db.execute(
        select(NegotiationSession.mode, NegotiationSession.state, func.count(NegotiationSession.id))
        .where(NegotiationSession.organization_id == organization_id, NegotiationSession.created_at >= since)
        .group_by(NegotiationSession.mode, NegotiationSession.state)
    ).all()

    live_sessions_by_state: dict[str, int] = {}
    simulation_sessions_by_state: dict[str, int] = {}
    for mode, state, cnt in session_mode_rows:
        if mode == "LIVE":
            live_sessions_by_state[state] = int(cnt)
        else:
            simulation_sessions_by_state[state] = int(cnt)

    total_rounds = int(
        db.scalar(
            select(func.count(NegotiationRound.id)).where(
                NegotiationRound.organization_id == organization_id, NegotiationRound.created_at >= since
            )
        )
        or 0
    )

    # Aggregate deterministic evaluation metrics, savings % vs opening, & cycle time from persisted rows only
    evaluations = list(
        db.scalars(
            select(NegotiationEvaluation).where(
                NegotiationEvaluation.organization_id == organization_id,
                NegotiationEvaluation.created_at >= since,
            )
        ).all()
    )
    avg_final_utility: float | None = None
    avg_constraint_compliance: float | None = None
    if evaluations:
        utilities = [
            float(ev.deterministic_metrics_json["final_utility"])
            for ev in evaluations
            if ev.deterministic_metrics_json.get("final_utility") is not None
        ]
        compliance = [
            float(ev.deterministic_metrics_json["constraint_compliance_rate"])
            for ev in evaluations
            if ev.deterministic_metrics_json.get("constraint_compliance_rate") is not None
        ]
        if utilities:
            avg_final_utility = round(sum(utilities) / len(utilities), 4)
        if compliance:
            avg_constraint_compliance = round(sum(compliance) / len(compliance), 4)

    # Real persisted Savings % vs Opening Price (LIVE sessions with >= 2 priced rounds) & Cycle Time
    window_sessions = list(
        db.scalars(
            select(NegotiationSession).where(
                NegotiationSession.organization_id == organization_id,
                NegotiationSession.created_at >= since,
            )
        ).all()
    )
    cycle_minutes: list[float] = []
    savings_pcts: list[float] = []
    if window_sessions:
        deal_roles = {
            row[0]: row[1]
            for row in db.execute(
                select(Deal.id, Deal.our_role).where(Deal.organization_id == organization_id)
            ).all()
        }
        session_ids = [s.id for s in window_sessions]
        rounds_by_session: dict[UUID, list[NegotiationRound]] = {}
        all_rounds = list(
            db.scalars(
                select(NegotiationRound)
                .where(
                    NegotiationRound.organization_id == organization_id,
                    NegotiationRound.session_id.in_(session_ids),
                )
                .order_by(NegotiationRound.round_number.asc())
            ).all()
        )
        for rnd in all_rounds:
            rounds_by_session.setdefault(rnd.session_id, []).append(rnd)

        def _extract_numeric_price(terms: dict[str, Any] | None) -> float | None:
            if not isinstance(terms, dict):
                return None
            for key in ("unit_price", "price", "total_price"):
                raw = terms.get(key)
                if raw is None or isinstance(raw, bool):
                    continue
                try:
                    val = float(raw)
                    if val > 0:
                        return val
                except (TypeError, ValueError):
                    continue
            return None

        for sess in window_sessions:
            if sess.closed_at is not None and sess.created_at is not None:
                delta_min = max(0.0, (sess.closed_at - sess.created_at).total_seconds() / 60.0)
                cycle_minutes.append(delta_min)

            if sess.mode == "LIVE":
                s_rounds = rounds_by_session.get(sess.id, [])
                priced = [p for r in s_rounds if (p := _extract_numeric_price(r.terms_json)) is not None]
                if len(priced) >= 2 and priced[0] > 0:
                    opening_p, latest_p = priced[0], priced[-1]
                    role = deal_roles.get(sess.deal_id, "BUYER")
                    pct = ((opening_p - latest_p) / opening_p * 100.0) if role == "BUYER" else ((latest_p - opening_p) / opening_p * 100.0)
                    savings_pcts.append(pct)

    avg_savings_pct_vs_opening = round(sum(savings_pcts) / len(savings_pcts), 2) if savings_pcts else None
    avg_cycle_time_minutes = round(sum(cycle_minutes) / len(cycle_minutes), 2) if cycle_minutes else None

    # 4. AI Telemetry & Human Approval Center Metrics
    ai_agg = db.execute(
        select(
            func.count(AiUsageLog.id),
            func.coalesce(func.sum(AiUsageLog.input_tokens), 0),
            func.coalesce(func.sum(AiUsageLog.output_tokens), 0),
            func.coalesce(func.sum(AiUsageLog.estimated_cost_usd), Decimal("0.000000")),
            func.avg(AiUsageLog.latency_ms),
        ).where(AiUsageLog.organization_id == organization_id, AiUsageLog.created_at >= since)
    ).one()
    injection_count = int(
        db.scalar(
            select(func.count(AiUsageLog.id)).where(
                AiUsageLog.organization_id == organization_id,
                AiUsageLog.created_at >= since,
                AiUsageLog.injection_detected.is_(True),
            )
        )
        or 0
    )
    validation_failures = int(
        db.scalar(
            select(func.count(AiUsageLog.id)).where(
                AiUsageLog.organization_id == organization_id,
                AiUsageLog.created_at >= since,
                AiUsageLog.validation_failed.is_(True),
            )
        )
        or 0
    )

    approval_rows = db.execute(
        select(ApprovalRequest.status, func.count(ApprovalRequest.id))
        .where(ApprovalRequest.organization_id == organization_id, ApprovalRequest.created_at >= since)
        .group_by(ApprovalRequest.status)
    ).all()
    approvals_by_status = {row[0]: int(row[1]) for row in approval_rows}
    approved_cnt = approvals_by_status.get("APPROVED", 0)
    rejected_cnt = approvals_by_status.get("REJECTED", 0)
    decided_cnt = approved_cnt + rejected_cnt
    approval_rate = round(approved_cnt / decided_cnt, 4) if decided_cnt > 0 else None

    # AI-suggestion acceptance rate (SEND_AI_REPLY approvals decided) & human-review rate
    ai_reply_approval_rows = db.execute(
        select(ApprovalRequest.status, func.count(ApprovalRequest.id))
        .where(
            ApprovalRequest.organization_id == organization_id,
            ApprovalRequest.created_at >= since,
            ApprovalRequest.action_type == "SEND_AI_REPLY",
        )
        .group_by(ApprovalRequest.status)
    ).all()
    ai_reply_map = {row[0]: int(row[1]) for row in ai_reply_approval_rows}
    ai_reply_approved = ai_reply_map.get("APPROVED", 0)
    ai_reply_decided = ai_reply_approved + ai_reply_map.get("REJECTED", 0)
    ai_suggestion_acceptance_rate = (
        round(ai_reply_approved / ai_reply_decided, 4) if ai_reply_decided > 0 else None
    )

    total_ai_calls = int(ai_agg[0] or 0)
    ai_requested_approvals = int(
        db.scalar(
            select(func.count(ApprovalRequest.id)).where(
                ApprovalRequest.organization_id == organization_id,
                ApprovalRequest.created_at >= since,
                ApprovalRequest.requested_by_type == "AI_AGENT",
            )
        )
        or 0
    )
    flagged_extractions = int(
        db.scalar(
            select(func.count(AiUsageLog.id)).where(
                AiUsageLog.organization_id == organization_id,
                AiUsageLog.created_at >= since,
                AiUsageLog.operation.in_(["commercial_offer_extraction", "attachment_offer_extraction"]),
                (AiUsageLog.injection_detected.is_(True) | AiUsageLog.validation_failed.is_(True)),
            )
        )
        or 0
    )
    human_review_rate = (
        round(min(1.0, (ai_requested_approvals + flagged_extractions) / total_ai_calls), 4)
        if total_ai_calls > 0
        else None
    )

    # 5. Connected Channels Summary
    channel_rows = db.execute(
        select(ConnectedAccount.provider, ConnectedAccount.status, func.count(ConnectedAccount.id))
        .where(ConnectedAccount.organization_id == organization_id)
        .group_by(ConnectedAccount.provider, ConnectedAccount.status)
    ).all()
    channels_summary = [
        {"provider": row[0], "status": row[1], "count": int(row[2])} for row in channel_rows
    ]

    return {
        "window_days": days,
        "provider_filter": provider.upper() if provider else None,
        "generated_at": now.isoformat(),
        "communication": {
            "total_conversations": total_conversations,
            "conversations_by_status": conversations_by_status,
            "conversations_by_provider": conversations_by_provider,
            "total_messages": total_messages,
            "messages_by_sender": messages_by_sender,
            "webhook_events_by_status": webhook_events_by_status,
        },
        "crm_and_leads": {
            "total_customers": total_customers,
            "total_leads": total_leads,
            "leads_by_status": leads_by_status,
            "avg_lead_score": avg_lead_score,
            "total_pipeline_value": float(total_pipeline_value or 0),
        },
        "negotiation": {
            "total_deals": total_deals,
            "live_sessions_total": sum(live_sessions_by_state.values()),
            "live_sessions_by_state": live_sessions_by_state,
            "simulation_sessions_total": sum(simulation_sessions_by_state.values()),
            "simulation_sessions_by_state": simulation_sessions_by_state,
            "total_rounds": total_rounds,
            "evaluations_count": len(evaluations),
            "avg_final_utility": avg_final_utility,
            "avg_constraint_compliance_rate": avg_constraint_compliance,
            "avg_savings_pct_vs_opening": avg_savings_pct_vs_opening,
            "avg_cycle_time_minutes": avg_cycle_time_minutes,
        },
        "ai_and_governance": {
            "total_ai_calls": total_ai_calls,
            "total_input_tokens": int(ai_agg[1] or 0),
            "total_output_tokens": int(ai_agg[2] or 0),
            "total_estimated_cost_usd": float(ai_agg[3] or 0),
            "avg_latency_ms": round(float(ai_agg[4]), 2) if ai_agg[4] is not None else None,
            "prompt_injections_detected": injection_count,
            "validation_failures": validation_failures,
            "approvals_by_status": approvals_by_status,
            "approval_rate": approval_rate,
            "ai_suggestion_acceptance_rate": ai_suggestion_acceptance_rate,
            "human_review_rate": human_review_rate,
        },
        "channels": channels_summary,
    }
