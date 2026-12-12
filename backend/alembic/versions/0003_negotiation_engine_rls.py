"""Milestone 3: Multi-Issue Deals, Deal Issues, Negotiation Sessions, Rounds, and Evaluations with PostgreSQL RLS.

Revision ID: 0003_negotiation_engine_rls
Revises: 0002_core_business_platform_rls
Create Date: 2026-12-08
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0003_negotiation_engine_rls"
down_revision: Union[str, None] = "0002_core_business_platform_rls"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Deals
    op.create_table(
        "deals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("customers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("lead_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("leads.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(250), nullable=False),
        sa.Column("deal_type", sa.String(64), nullable=False, server_default="COMMERCIAL_CONTRACT"),
        sa.Column("our_role", sa.String(16), nullable=False, server_default="SELLER"),
        sa.Column("currency", sa.String(8), nullable=False, server_default="USD"),
        sa.Column("status", sa.String(24), nullable=False, server_default="ACTIVE"),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("our_role IN ('SELLER', 'BUYER')", name="ck_deals_our_role"),
        sa.CheckConstraint("status IN ('DRAFT', 'ACTIVE', 'WON', 'LOST', 'CANCELLED')", name="ck_deals_status"),
    )
    op.create_index("ix_deals_org_updated", "deals", ["organization_id", "updated_at"])

    # 2. Deal Issues (multi-issue weighted preferences & hard constraints)
    op.create_table(
        "deal_issues",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("deal_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("deals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("issue_key", sa.String(64), nullable=False),
        sa.Column("label", sa.String(160), nullable=False),
        sa.Column("issue_type", sa.String(24), nullable=False, server_default="NUMERIC"),
        sa.Column("direction", sa.String(24), nullable=False, server_default="HIGHER_IS_BETTER"),
        sa.Column("weight", sa.Numeric(6, 4), nullable=False),
        sa.Column("utility_curve", sa.String(24), nullable=False, server_default="LINEAR"),
        sa.Column("target_value_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("reservation_value_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("hard_min", sa.Numeric(16, 4), nullable=True),
        sa.Column("hard_max", sa.Numeric(16, 4), nullable=True),
        sa.Column("curve_params_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.UniqueConstraint("deal_id", "issue_key", name="uq_deal_issues_deal_key"),
        sa.CheckConstraint("issue_type IN ('NUMERIC', 'CATEGORICAL')", name="ck_deal_issues_type"),
        sa.CheckConstraint("direction IN ('HIGHER_IS_BETTER', 'LOWER_IS_BETTER')", name="ck_deal_issues_direction"),
        sa.CheckConstraint("weight > 0 AND weight <= 1", name="ck_deal_issues_weight"),
        sa.CheckConstraint(
            "utility_curve IN ('LINEAR', 'PIECEWISE_LINEAR', 'THRESHOLD', 'NONLINEAR', 'CATEGORICAL')",
            name="ck_deal_issues_curve",
        ),
    )
    op.create_index("ix_deal_issues_org_deal", "deal_issues", ["organization_id", "deal_id"])

    # 3. Negotiation Sessions (LIVE vs SIMULATION strictly segregated + optimistic locking)
    op.create_table(
        "negotiation_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("deal_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("deals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False, server_default="LIVE"),
        sa.Column("state", sa.String(24), nullable=False, server_default="INITIALIZED"),
        sa.Column("batna_utility", sa.Numeric(6, 4), nullable=False, server_default="0.3000"),
        sa.Column("batna_description", sa.Text(), nullable=False, server_default=""),
        sa.Column("max_rounds", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("opponent_sim_config_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("final_agreement_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("mode IN ('LIVE', 'SIMULATION')", name="ck_neg_sessions_mode"),
        sa.CheckConstraint(
            "state IN ('CREATED', 'INITIALIZED', 'NEGOTIATING', 'ACCEPTED', 'REJECTED', 'DEADLOCK', 'EXPIRED', 'CANCELLED')",
            name="ck_neg_sessions_state",
        ),
        sa.CheckConstraint("batna_utility >= 0 AND batna_utility <= 1", name="ck_neg_sessions_batna_range"),
        sa.CheckConstraint("max_rounds >= 1 AND max_rounds <= 50", name="ck_neg_sessions_max_rounds"),
    )
    op.create_index("ix_neg_sessions_org_deal", "negotiation_sessions", ["organization_id", "deal_id"])

    # 4. Negotiation Rounds
    op.create_table(
        "negotiation_rounds",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("session_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("negotiation_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("round_number", sa.Integer(), nullable=False),
        sa.Column("actor", sa.String(24), nullable=False),
        sa.Column("action_type", sa.String(32), nullable=False),
        sa.Column("terms_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("utility_score", sa.Numeric(6, 4), nullable=True),
        sa.Column("utility_breakdown_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("constraint_violations_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("is_feasible", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("message_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("actor IN ('OUR_TEAM', 'COUNTERPARTY', 'SIM_OPPONENT')", name="ck_neg_rounds_actor"),
        sa.CheckConstraint(
            "action_type IN ('OFFER', 'COUNTEROFFER', 'ACCEPT', 'REJECT', 'REQUEST_INFORMATION', 'WALK_AWAY')",
            name="ck_neg_rounds_action",
        ),
    )
    op.create_index("ix_neg_rounds_org_session_num", "negotiation_rounds", ["organization_id", "session_id", "round_number"])

    # 5. Negotiation Evaluations (deterministic metrics separated from optional AI semantic eval)
    op.create_table(
        "negotiation_evaluations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("session_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("negotiation_sessions.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("deterministic_metrics_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("ai_semantic_eval_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_neg_eval_org_session", "negotiation_evaluations", ["organization_id", "session_id"])

    # Grants & Fail-Closed PostgreSQL Row-Level Security
    tenant_tables = [
        "deals",
        "deal_issues",
        "negotiation_sessions",
        "negotiation_rounds",
        "negotiation_evaluations",
    ]
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'nexa_app') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO nexa_app;
          END IF;
        END
        $$;
        """
    )
    for table in tenant_tables:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation_{table} ON {table}
            USING (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
            WITH CHECK (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid);
            """
        )


def downgrade() -> None:
    op.drop_table("negotiation_evaluations")
    op.drop_table("negotiation_rounds")
    op.drop_table("negotiation_sessions")
    op.drop_table("deal_issues")
    op.drop_table("deals")
