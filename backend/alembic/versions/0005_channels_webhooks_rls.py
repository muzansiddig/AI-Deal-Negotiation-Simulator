"""Milestone 5: Connected Social Channel Accounts, Idempotent Webhook Events, RLS, and Safe Webhook Tenant Resolver.

Revision ID: 0005_channels_webhooks_rls
Revises: 0004_ai_kb_approvals_rls
Create Date: 2026-12-08
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0005_channels_webhooks_rls"
down_revision: Union[str, None] = "0004_ai_kb_approvals_rls"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Connected Channel Accounts (encrypted credentials at rest; strict org RLS)
    op.create_table(
        "connected_accounts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("display_name", sa.String(160), nullable=False),
        sa.Column("external_account_id", sa.String(160), nullable=False, server_default=""),
        sa.Column("status", sa.String(24), nullable=False, server_default="CONNECTED"),
        sa.Column("credentials_encrypted", sa.Text(), nullable=False),
        sa.Column("webhook_secret_hash", sa.String(64), nullable=False),
        sa.Column("webhook_url", sa.String(500), nullable=True),
        sa.Column("last_health_check_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("provider IN ('TELEGRAM', 'WHATSAPP', 'INSTAGRAM')", name="ck_connected_accounts_provider"),
        sa.CheckConstraint("status IN ('CONNECTED', 'DISCONNECTED', 'ERROR')", name="ck_connected_accounts_status"),
    )
    op.create_index("ix_connected_accounts_org_provider", "connected_accounts", ["organization_id", "provider", "status"])

    # 2. Webhook Events (idempotent replay & deduplication ledger)
    op.create_table(
        "webhook_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("connected_account_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("connected_accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("external_event_id", sa.String(160), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="PROCESSED"),
        sa.Column("payload_summary_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("error_message", sa.Text(), nullable=False, server_default=""),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("connected_account_id", "external_event_id", name="uq_webhook_events_account_ext"),
        sa.CheckConstraint("provider IN ('TELEGRAM', 'WHATSAPP', 'INSTAGRAM')", name="ck_webhook_events_provider"),
        sa.CheckConstraint("status IN ('PROCESSED', 'DUPLICATE_IGNORED', 'FAILED')", name="ck_webhook_events_status"),
    )
    op.create_index("ix_webhook_events_org_received", "webhook_events", ["organization_id", "received_at"])

    # Grants & Fail-Closed PostgreSQL Row-Level Security
    tenant_tables = ["connected_accounts", "webhook_events"]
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

    # Narrow SECURITY DEFINER resolver for authenticated server-to-server webhooks:
    # Returns ONLY organization_id when BOTH account_id AND SHA-256 webhook secret hash match a CONNECTED account.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION resolve_webhook_account(p_account_id uuid, p_secret_hash text)
        RETURNS uuid
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
        DECLARE
            v_org_id uuid;
        BEGIN
            SELECT organization_id
              INTO v_org_id
              FROM connected_accounts
             WHERE id = p_account_id
               AND webhook_secret_hash = p_secret_hash
               AND status = 'CONNECTED'
             LIMIT 1;
            RETURN v_org_id;
        END;
        $$;
        """
    )
    op.execute(
        """
        REVOKE ALL ON FUNCTION resolve_webhook_account(uuid, text) FROM PUBLIC;
        DO $$
        BEGIN
          IF EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'nexa_app') THEN
            GRANT EXECUTE ON FUNCTION resolve_webhook_account(uuid, text) TO nexa_app;
          END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS resolve_webhook_account(uuid, text);")
    op.drop_table("webhook_events")
    op.drop_table("connected_accounts")
