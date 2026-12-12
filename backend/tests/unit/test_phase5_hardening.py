"""Phase 5 unit tests: Read-only MCP protocol, SIMULATION-only personas & scorecard, Prometheus metrics."""

from decimal import Decimal
import uuid

import pytest

from app.core.errors import ValidationDomainError
from app.core.observability import PrometheusRegistry, normalize_metric_path
from app.domain.negotiation.models import (
    IssueDirection,
    IssueSpec,
    IssueType,
    NegotiationAction,
    NegotiationMode,
    OpponentConfig,
    UtilityCurve,
)
from app.domain.negotiation.opponent_personas import (
    PERSONA_PROFILES,
    build_simulation_scorecard,
    get_persona_profile,
    simulate_persona_opponent_turn,
)
from app.infrastructure.ai.provider import AiGenerationResult
from app.infrastructure.ai.schemas import AiReplySuggestionOutput, CustomerIntent
from app.infrastructure.mcp.server import READ_ONLY_TOOLS, handle_mcp_jsonrpc


def _sample_issues() -> list[IssueSpec]:
    return [
        IssueSpec(
            issue_key="unit_price",
            label="Unit Price",
            issue_type=IssueType.NUMERIC,
            direction=IssueDirection.LOWER_IS_BETTER,
            weight=0.7,
            utility_curve=UtilityCurve.LINEAR,
            target_value=90.0,
            reservation_value=110.0,
            hard_min=70.0,
            hard_max=110.0,
        ),
        IssueSpec(
            issue_key="delivery_days",
            label="Delivery Days",
            issue_type=IssueType.NUMERIC,
            direction=IssueDirection.LOWER_IS_BETTER,
            weight=0.3,
            utility_curve=UtilityCurve.LINEAR,
            target_value=7.0,
            reservation_value=21.0,
            hard_min=1.0,
            hard_max=21.0,
        ),
    ]


class _HallucinatingPersonaLLM:
    """Fake LLM that injects a fabricated discount number not in the approved candidate."""

    def draft_reply(self, **_kwargs) -> AiGenerationResult:
        return AiGenerationResult(
            output=AiReplySuggestionOutput(
                intent=CustomerIntent.PRICING_INQUIRY,
                sentiment="NEUTRAL",
                detected_objections=[],
                language="en",
                confidence=0.9,
                requires_escalation=False,
                grounded_chunk_ids=[],
                proposed_discount_pct=Decimal("0"),
                proposed_reply="Sure! We can offer unit_price 999999 and 50% special secret rebate.",
            ),
            provider="mock-llm",
            model="mock-v1",
            prompt_version="test",
            input_tokens=10,
            output_tokens=10,
            estimated_cost_usd=Decimal("0"),
            latency_ms=5,
            validation_failed=False,
            injection_detected=False,
            matched_injection_rules=[],
        )


def test_mcp_jsonrpc_initialize_list_and_write_rejection():
    org_id = uuid.uuid4()
    init_res = handle_mcp_jsonrpc(
        db=None,  # type: ignore[arg-type]
        organization_id=org_id,
        request_payload={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
    )
    assert init_res["result"]["serverInfo"]["name"] == "nexanegotiation-mcp"

    list_res = handle_mcp_jsonrpc(
        db=None,  # type: ignore[arg-type]
        organization_id=org_id,
        request_payload={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    )
    tools = list_res["result"]["tools"]
    assert {t["name"] for t in tools} == {"evaluate_offer", "compute_zopa", "list_strategies"}
    assert all(t["annotations"]["readOnlyHint"] is True for t in READ_ONLY_TOOLS)
    assert all(t["annotations"]["destructiveHint"] is False for t in READ_ONLY_TOOLS)

    # Attempt to call a hypothetical mutating tool must fail with JSON-RPC -32601
    write_attempt = handle_mcp_jsonrpc(
        db=None,  # type: ignore[arg-type]
        organization_id=org_id,
        request_payload={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "accept_offer", "arguments": {"session_id": str(uuid.uuid4())}},
        },
    )
    assert write_attempt["error"]["code"] == -32601


def test_persona_opponent_strictly_segregated_from_live_mode():
    issues = _sample_issues()
    with pytest.raises(ValidationDomainError, match="SIMULATION_ONLY_FEATURE"):
        simulate_persona_opponent_turn(
            session_mode=NegotiationMode.LIVE,
            our_issues=issues,
            incoming_terms={"unit_price": 95, "delivery_days": 10},
            config=OpponentConfig(difficulty="HARD"),
            round_number=1,
        )

    with pytest.raises(ValidationDomainError, match="SIMULATION_ONLY_FEATURE"):
        build_simulation_scorecard(
            session_mode=NegotiationMode.LIVE,
            session_state="ACCEPTED",
            difficulty="MEDIUM",
            batna_utility=0.3,
            max_rounds=6,
            our_role="BUYER",
            rounds=[],
        )


def test_persona_difficulties_and_llm_hallucination_guard():
    assert set(PERSONA_PROFILES.keys()) == {"EASY", "MEDIUM", "HARD"}
    assert get_persona_profile("EASY").acceptance_utility_threshold < get_persona_profile("HARD").acceptance_utility_threshold

    issues = _sample_issues()
    decision = simulate_persona_opponent_turn(
        session_mode=NegotiationMode.SIMULATION,
        our_issues=issues,
        incoming_terms={"unit_price": 85.0, "delivery_days": 7.0},
        config=OpponentConfig(style="HARDLINER", difficulty="HARD"),
        round_number=1,
        language="en",
        llm_provider=_HallucinatingPersonaLLM(),
    )
    assert decision.action in (NegotiationAction.COUNTEROFFER, NegotiationAction.ACCEPT, NegotiationAction.WALK_AWAY)
    # Hallucinated number "999999" and "50%" MUST NOT survive post-validation
    assert "999999" not in decision.message
    assert "50%" not in decision.message
    assert "Hardliner Sole-Source Distributor" in decision.message


def test_simulation_scorecard_grading_and_coaching():
    sc = build_simulation_scorecard(
        session_mode=NegotiationMode.SIMULATION,
        session_state="ACCEPTED",
        difficulty="MEDIUM",
        batna_utility=0.35,
        max_rounds=6,
        our_role="BUYER",
        rounds=[
            {"round_number": 1, "terms_json": {"unit_price": 105.0}, "utility_score": 0.45, "is_feasible": True},
            {"round_number": 2, "terms_json": {"unit_price": 92.0}, "utility_score": 0.88, "is_feasible": True},
        ],
    )
    assert sc["mode"] == "SIMULATION"
    assert sc["grade"] == "A"
    assert sc["savings_pct_vs_opening"] == 12.38
    assert sc["constraint_compliance_rate"] == 1.0
    assert sc["surplus_over_batna"] == 0.53
    assert len(sc["coaching_feedback"]) >= 1


def test_prometheus_registry_normalizes_uuids_and_renders_exposition():
    raw_path = f"/api/v1/negotiations/{uuid.uuid4()}/offers"
    assert normalize_metric_path(raw_path) == "/api/v1/negotiations/{id}/offers"
    assert normalize_metric_path("/api/v1/items/12345/details") == "/api/v1/items/{id}/details"

    reg = PrometheusRegistry()
    reg.observe_http_request(method="POST", path=raw_path, status_code=201, duration_seconds=0.042)
    reg.record_rate_limit_rejection(path="/api/v1/auth/login")
    text = reg.render_prometheus_text()

    assert 'nexa_http_requests_total{method="POST",path="/api/v1/negotiations/{id}/offers",status="201"} 1' in text
    assert 'nexa_http_request_duration_seconds_bucket{method="POST",path="/api/v1/negotiations/{id}/offers",le="0.05"} 1' in text
    assert 'nexa_http_request_duration_seconds_count{method="POST",path="/api/v1/negotiations/{id}/offers"} 1' in text
    assert 'nexa_rate_limit_rejections_total{path="/api/v1/auth/login"} 1' in text
    assert "nexa_process_uptime_seconds " in text
