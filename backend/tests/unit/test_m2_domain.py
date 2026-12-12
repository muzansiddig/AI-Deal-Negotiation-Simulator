from decimal import Decimal
import pytest

from app.core.errors import ValidationDomainError
from app.domain.conversations.state_machine import (
    ConversationStatus,
    validate_conversation_transition,
)
from app.domain.customers.provenance import DataProvenance, merge_customer_attributes
from app.domain.leads.scoring import LeadQualificationCriteria, calculate_lead_qualification_score


def test_conversation_fsm_valid_and_illegal_transitions():
    assert validate_conversation_transition(ConversationStatus.OPEN, ConversationStatus.WAITING_FOR_HUMAN) == ConversationStatus.WAITING_FOR_HUMAN
    assert validate_conversation_transition(ConversationStatus.RESOLVED, ConversationStatus.CLOSED) == ConversationStatus.CLOSED
    assert validate_conversation_transition(ConversationStatus.CLOSED, ConversationStatus.OPEN) == ConversationStatus.OPEN

    # CLOSED cannot jump straight to RESOLVED or WAITING_FOR_CUSTOMER
    with pytest.raises(ValidationDomainError):
        validate_conversation_transition(ConversationStatus.CLOSED, ConversationStatus.RESOLVED)
    with pytest.raises(ValidationDomainError):
        validate_conversation_transition(ConversationStatus.CLOSED, ConversationStatus.WAITING_FOR_CUSTOMER)


def test_customer_provenance_prevents_ai_inferred_overwriting_verified():
    existing = merge_customer_attributes(
        {},
        {"annual_budget": {"value": "$120k", "provenance": DataProvenance.VERIFIED.value}},
    )
    assert existing["annual_budget"]["provenance"] == "VERIFIED"

    # AI inference attempts to overwrite VERIFIED fact -> blocked & stored as unverified_suggestion
    merged = merge_customer_attributes(
        existing,
        {"annual_budget": {"value": "$60k", "provenance": DataProvenance.AI_INFERRED.value, "confidence": 0.45}},
    )
    assert merged["annual_budget"]["value"] == "$120k"
    assert merged["annual_budget"]["provenance"] == "VERIFIED"
    assert merged["annual_budget"]["unverified_suggestion"]["value"] == "$60k"
    assert merged["annual_budget"]["unverified_suggestion"]["provenance"] == "AI_INFERRED"


def test_deterministic_lead_qualification_scoring_is_explainable():
    high = calculate_lead_qualification_score(
        LeadQualificationCriteria(
            has_confirmed_budget=True,
            is_decision_maker=True,
            has_clear_need=True,
            timeline_days=21,
            estimated_value=Decimal("75000"),
            verified_contact_channels=2,
        )
    )
    assert high["score"] == 100
    assert high["recommended_status"] == "QUALIFIED"
    assert len(high["breakdown"]) == 6

    low = calculate_lead_qualification_score(LeadQualificationCriteria())
    assert low["score"] == 0
    assert low["recommended_status"] == "NEW"
