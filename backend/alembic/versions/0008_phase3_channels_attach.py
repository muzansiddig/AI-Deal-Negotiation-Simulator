"""Phase 3: Email & WhatsApp Cloud API channels, Offer Attachments table (FORCE RLS),
and narrow SECURITY DEFINER helpers for WhatsApp HMAC verification & RLS-safe worker dispatch.

Revision ID: 0008_phase3_channels_attach
Revises: 0007_phase5_refresh_tokens
Create Date: 2026-12-12
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0008_phase3_channels_attach"
down_revision: Union[str, None] = "0007_phase5_refresh_tokens"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Expand connected_accounts & webhook_events provider constraints to include EMAIL
    op.drop_constraint("ck_connected_accounts_provider", "connected_accounts", type_="check")
    op.create_check_constraint(
        "ck_connected_accounts_provider",
        "connected_accounts",
        "provider IN ('TELEGRAM', 'WHATSAPP', 'INSTAGRAM', 'EMAIL')",
    )

    op.drop_constraint("ck_webhook_events_provider", "webhook_events", type_="check")
    op.create_check_constraint(
        "ck_webhook_events_provider",
        "webhook_events",
        "provider IN ('TELEGRAM', 'WHATSAPP', 'INSTAGRAM', 'EMAIL')",
    )

    # 2. Offer Attachments table (PDF/XLSX/DOCX ingestion with page/cell provenance + FORCE RLS)
    op.create_table(
        "offer_attachments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "conversation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "message_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("messages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("filename", sa.String(260), nullable=False),
        sa.Column("content_type", sa.String(120), nullable=False),
        sa.Column("file_sha256", sa.String(64), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("extracted_text", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "evidence_map_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "extraction_result_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "uploaded_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("byte_size > 0", name="ck_offer_attachments_byte_size_positive"),
    )
    op.create_index("ix_offer_attachments_org_conv", "offer_attachments", ["organization_id", "conversation_id"])
    op.create_index("ix_offer_attachments_org_sha", "offer_attachments", ["organization_id", "file_sha256"])

    # Grants & Fail-Closed PostgreSQL Row-Level Security
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'nexa_app') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE offer_attachments TO nexa_app;
          END IF;
        END
        $$;
        """
    )
    op.execute("ALTER TABLE offer_attachments ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE offer_attachments FORCE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY tenant_isolation_offer_attachments ON offer_attachments
        USING (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)
        WITH CHECK (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid);
        """
    )

    # 3. Narrow SECURITY DEFINER resolver for Meta WhatsApp HMAC-SHA256 webhook verification
    op.execute(
        """
        CREATE OR REPLACE FUNCTION resolve_whatsapp_webhook_account(p_account_id uuid)
        RETURNS TABLE(organization_id uuid, credentials_encrypted text)
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
        BEGIN
            RETURN QUERY
            SELECT ca.organization_id, ca.credentials_encrypted
              FROM connected_accounts ca
             WHERE ca.id = p_account_id
               AND ca.provider = 'WHATSAPP'
               AND ca.status = 'CONNECTED'
             LIMIT 1;
        END;
        $$;
        """
    )
    op.execute(
        """
        REVOKE ALL ON FUNCTION resolve_whatsapp_webhook_account(uuid) FROM PUBLIC;
        DO $$
        BEGIN
          IF EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'nexa_app') THEN
            GRANT EXECUTE ON FUNCTION resolve_whatsapp_webhook_account(uuid) TO nexa_app;
          END IF;
        END
        $$;
        """
    )

    # 4. Narrow SECURITY DEFINER helper so outbox worker (running as non-superuser nexa_app)
    #    can discover org IDs with due PENDING jobs without bypassing RLS on job rows.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION list_orgs_with_due_jobs(p_limit int DEFAULT 50)
        RETURNS TABLE(organization_id uuid)
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
        BEGIN
            RETURN QUERY
            SELECT DISTINCT bj.organization_id
              FROM background_jobs bj
             WHERE bj.status = 'PENDING'
               AND (bj.run_after IS NULL OR bj.run_after <= now())
             LIMIT p_limit;
        END;
        $$;
        """
    )
    op.execute(
        """
        REVOKE ALL ON FUNCTION list_orgs_with_due_jobs(int) FROM PUBLIC;
        DO $$
        BEGIN
          IF EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'nexa_app') THEN
            GRANT EXECUTE ON FUNCTION list_orgs_with_due_jobs(int) TO nexa_app;
          END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS list_orgs_with_due_jobs(int);")
    op.execute("DROP FUNCTION IF EXISTS resolve_whatsapp_webhook_account(uuid);")
    op.drop_table("offer_attachments")

    op.execute("DELETE FROM webhook_events WHERE provider = 'EMAIL';")
    op.execute("DELETE FROM connected_accounts WHERE provider = 'EMAIL';")

    op.drop_constraint("ck_webhook_events_provider", "webhook_events", type_="check")
    op.create_check_constraint(
        "ck_webhook_events_provider",
        "webhook_events",
        "provider IN ('TELEGRAM', 'WHATSAPP', 'INSTAGRAM')",
    )

    op.drop_constraint("ck_connected_accounts_provider", "connected_accounts", type_="check")
    op.create_check_constraint(
        "ck_connected_accounts_provider",
        "connected_accounts",
        "provider IN ('TELEGRAM', 'WHATSAPP', 'INSTAGRAM')",
    )
