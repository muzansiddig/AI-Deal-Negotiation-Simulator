from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.v1.deals import to_deal_response, to_session_summary
from app.api.v1.deps import TenantContext, require_permission
from app.api.v1.schemas_m3 import (
    AcceptNegotiationRequest,
    NegotiationEvaluationResponse,
    NegotiationRoundResponse,
    RejectNegotiationRequest,
    SubmitOfferRequest,
)
from app.application import negotiation_service
from app.core.errors import NotFoundError
from app.core.rbac import Permission
from app.infrastructure.db.session import get_db

router = APIRouter(prefix="/negotiations", tags=["negotiations"])


def _to_round(r) -> NegotiationRoundResponse:
    return NegotiationRoundResponse(
        id=r.id,
        session_id=r.session_id,
        round_number=r.round_number,
        actor=r.actor,
        action_type=r.action_type,
        terms=r.terms_json or {},
        utility_score=r.utility_score,
        utility_breakdown=r.utility_breakdown_json or [],
        constraint_violations=r.constraint_violations_json or [],
        is_feasible=r.is_feasible,
        message_text=r.message_text or "",
        created_at=r.created_at,
    )


def _to_eval(ev) -> NegotiationEvaluationResponse:
    return NegotiationEvaluationResponse(
        id=ev.id,
        session_id=ev.session_id,
        deterministic_metrics=ev.deterministic_metrics_json or {},
        ai_semantic_eval=ev.ai_semantic_eval_json,
        created_at=ev.created_at,
    )


@router.get("/{session_id}", response_model=dict)
def get_negotiation_workspace(
    session_id: UUID,
    ctx: TenantContext = Depends(require_permission(Permission.DEAL_READ)),
    db: Session = Depends(get_db),
) -> dict:
    ws = negotiation_service.get_negotiation_workspace(
        db, organization_id=ctx.organization_id, session_id=session_id
    )
    return {
        "session": to_session_summary(ws["session"]).model_dump(mode="json"),
        "deal": to_deal_response(ws["deal"]).model_dump(mode="json"),
        "rounds": [_to_round(r).model_dump(mode="json") for r in ws["rounds"]],
        "zopa": ws["zopa"],
        "strategies": ws["strategies"],
        "evaluation": _to_eval(ws["evaluation"]).model_dump(mode="json") if ws["evaluation"] else None,
    }


@router.get("/{session_id}/rounds", response_model=list[NegotiationRoundResponse])
def get_rounds(
    session_id: UUID,
    ctx: TenantContext = Depends(require_permission(Permission.DEAL_READ)),
    db: Session = Depends(get_db),
) -> list[NegotiationRoundResponse]:
    ws = negotiation_service.get_negotiation_workspace(
        db, organization_id=ctx.organization_id, session_id=session_id
    )
    return [_to_round(r) for r in ws["rounds"]]


@router.get("/{session_id}/evaluation", response_model=NegotiationEvaluationResponse)
def get_evaluation(
    session_id: UUID,
    ctx: TenantContext = Depends(require_permission(Permission.DEAL_READ)),
    db: Session = Depends(get_db),
) -> NegotiationEvaluationResponse:
    ws = negotiation_service.get_negotiation_workspace(
        db, organization_id=ctx.organization_id, session_id=session_id
    )
    if ws["evaluation"] is None:
        raise NotFoundError("Negotiation evaluation is generated when the session concludes.")
    return _to_eval(ws["evaluation"])


@router.get("/{session_id}/scorecard", response_model=dict)
def get_simulation_scorecard(
    session_id: UUID,
    ctx: TenantContext = Depends(require_permission(Permission.DEAL_READ)),
    db: Session = Depends(get_db),
) -> dict:
    return negotiation_service.get_simulation_scorecard(
        db, organization_id=ctx.organization_id, session_id=session_id
    )


@router.post("/{session_id}/offers", response_model=dict, status_code=status.HTTP_201_CREATED)
def submit_offer(
    session_id: UUID,
    payload: SubmitOfferRequest,
    ctx: TenantContext = Depends(require_permission(Permission.NEGOTIATION_EXECUTE)),
    db: Session = Depends(get_db),
) -> dict:
    result = negotiation_service.submit_offer(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        session_id=session_id,
        actor=payload.actor,
        terms=payload.terms,
        message_text=payload.message_text,
        expected_version=payload.expected_version,
        ip_address=ctx.ip_address,
    )
    return {
        "session": to_session_summary(result["session"]).model_dump(mode="json"),
        "submitted_round": _to_round(result["submitted_round"]).model_dump(mode="json"),
        "opponent_round": _to_round(result["opponent_round"]).model_dump(mode="json")
        if result["opponent_round"]
        else None,
        "offer_evaluation": result["offer_evaluation"],
    }


@router.post("/{session_id}/accept", response_model=dict)
def accept(
    session_id: UUID,
    payload: AcceptNegotiationRequest,
    ctx: TenantContext = Depends(require_permission(Permission.NEGOTIATION_EXECUTE)),
    db: Session = Depends(get_db),
) -> dict:
    res = negotiation_service.accept_negotiation(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        session_id=session_id,
        expected_version=payload.expected_version,
        note=payload.note,
        ip_address=ctx.ip_address,
    )
    return {
        "session": to_session_summary(res["session"]).model_dump(mode="json"),
        "evaluation": _to_eval(res["evaluation"]).model_dump(mode="json"),
    }


@router.post("/{session_id}/reject", response_model=dict)
def reject(
    session_id: UUID,
    payload: RejectNegotiationRequest,
    ctx: TenantContext = Depends(require_permission(Permission.NEGOTIATION_EXECUTE)),
    db: Session = Depends(get_db),
) -> dict:
    res = negotiation_service.reject_negotiation(
        db,
        organization_id=ctx.organization_id,
        actor_user_id=ctx.user.id,
        session_id=session_id,
        expected_version=payload.expected_version,
        reason=payload.reason,
        cancel=payload.cancel,
        ip_address=ctx.ip_address,
    )
    return {
        "session": to_session_summary(res["session"]).model_dump(mode="json"),
        "evaluation": _to_eval(res["evaluation"]).model_dump(mode="json"),
    }
