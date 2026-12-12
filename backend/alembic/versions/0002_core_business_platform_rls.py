"""Milestone 2: Customers CRM (with provenance), Unified Inbox Conversations/Messages/Events, and Leads with PostgreSQL RLS.

Revision ID: 0002_core_business_platform_rls
Revises: 0001_initial_foundation_rls
Create Date: 2026-12-08
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002_core_business_platform_rls"
down_revision: Union[str, None] = "0001_initial_foundation_rls"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Customers (CRM with provenance-tagged attributes)
    op.create_table(
        "customers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("display_name", sa.String(200), nullable=False),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("phone", sa.String(64), nullable=True),
        sa.Column("attributes_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("preferences_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("interests_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("objections_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("tags_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_customers_org_updated", "customers", ["organization_id", "updated_at"])
    op.create_index("ix_customers_org_email", "customers", ["organization_id", "email"])

    # 2. Customer Social Identities
    op.create_table(
        "customer_identities",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("customers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("external_sender_id", sa.String(200), nullable=False),
        sa.Column("display_handle", sa.String(200), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "provider", "external_sender_id", name="uq_customer_identities_org_provider_sender"),
        sa.CheckConstraint("provider IN ('TELEGRAM', 'WHATSAPP', 'INSTAGRAM', 'WEB', 'EMAIL')", name="ck_customer_identities_provider"),
    )
    op.create_index("ix_customer_identities_customer", "customer_identities", ["organization_id", "customer_id"])

    # 3. Conversations (Unified Inbox with explicit state machine & optimistic concurrency version)
    op.create_table(
        "conversations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("customers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False, server_default="WEB"),
        sa.Column("interaction_type", sa.String(32), nullable=False, server_default="PRIVATE_MESSAGE"),
        sa.Column("subject", sa.String(250), nullable=False, server_default=""),
        sa.Column("status", sa.String(32), nullable=False, server_default="OPEN"),
        sa.Column("priority", sa.String(16), nullable=False, server_default="NORMAL"),
        sa.Column("assigned_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("tags_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("unread_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("provider IN ('TELEGRAM', 'WHATSAPP', 'INSTAGRAM', 'WEB', 'EMAIL')", name="ck_conversations_provider"),
        sa.CheckConstraint("interaction_type IN ('PRIVATE_MESSAGE', 'PUBLIC_COMMENT')", name="ck_conversations_interaction_type"),
        sa.CheckConstraint(
            "status IN ('OPEN', 'PENDING', 'WAITING_FOR_CUSTOMER', 'WAITING_FOR_HUMAN', 'RESOLVED', 'CLOSED')",
            name="ck_conversations_status",
        ),
        sa.CheckConstraint("priority IN ('LOW', 'NORMAL', 'HIGH', 'URGENT')", name="ck_conversations_priority"),
    )
    op.create_index("ix_conversations_org_status_last_msg", "conversations", ["organization_id", "status", "last_message_at"])
    op.create_index("ix_conversations_org_customer", "conversations", ["organization_id", "customer_id"])

    # 4. Messages (normalized internal message model)
    op.create_table(
        "messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("external_message_id", sa.String(200), nullable=True),
        sa.Column("sender_type", sa.String(32), nullable=False),
        sa.Column("sender_id", sa.String(120), nullable=True),
        sa.Column("message_type", sa.String(32), nullable=False, server_default="TEXT"),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("attachments_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("reply_to_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messages.id", ondelete="SET NULL"), nullable=True),
        sa.Column("delivery_status", sa.String(24), nullable=False, server_default="RECEIVED"),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("organization_id", "conversation_id", "external_message_id", name="uq_messages_org_conv_external_id"),
        sa.CheckConstraint("sender_type IN ('CUSTOMER', 'HUMAN_AGENT', 'AI_AGENT', 'SYSTEM')", name="ck_messages_sender_type"),
        sa.CheckConstraint("message_type IN ('TEXT', 'INTERNAL_NOTE', 'ATTACHMENT', 'SYSTEM_EVENT')", name="ck_messages_message_type"),
        sa.CheckConstraint("delivery_status IN ('RECEIVED', 'QUEUED', 'SENT', 'DELIVERED', 'FAILED')", name="ck_messages_delivery_status"),
    )
    op.create_index("ix_messages_org_conv_created", "messages", ["organization_id", "conversation_id", "created_at"])

    # 5. Conversation Events (immutable transition & assignment timeline)
    op.create_table(
        "conversation_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("from_status", sa.String(32), nullable=True),
        sa.Column("to_status", sa.String(32), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_conv_events_org_conv", "conversation_events", ["organization_id", "conversation_id", "created_at"])

    # 6. Leads (with deterministic explainable qualification scoring)
    op.create_table(
        "leads",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("customers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source", sa.String(64), nullable=False, server_default="INBOX"),
        sa.Column("status", sa.String(24), nullable=False, server_default="NEW"),
        sa.Column("qualification_score", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("score_breakdown_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("criteria_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("assigned_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("estimated_value", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("currency", sa.String(8), nullable=False, server_default="USD"),
        sa.Column("expected_close_date", sa.Date(), nullable=True),
        sa.Column("tags_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "status IN ('NEW', 'CONTACTED', 'QUALIFIED', 'UNQUALIFIED', 'PROPOSAL', 'NEGOTIATION', 'WON', 'LOST')",
            name="ck_leads_status",
        ),
        sa.CheckConstraint("qualification_score >= 0 AND qualification_score <= 100", name="ck_leads_score_range"),
        sa.CheckConstraint("estimated_value >= 0", name="ck_leads_value_nonneg"),
    )
    op.create_index("ix_leads_org_status", "leads", ["organization_id", "status", "updated_at"])
    op.create_index("ix_leads_org_customer", "leads", ["organization_id", "customer_id"])

    # Grant DML to nexa_app & apply fail-closed Row-Level Security to every new tenant-owned table
    tenant_tables = [
        "customers",
        "customer_identities",
        "conversations",
        "messages",
        "conversation_events",
        "leads",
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
    op.drop_table("leads")
    op.drop_table("conversation_events")
    op.drop_table("messages")
    op.drop_table("conversations")
    op.drop_table("customer_identities")
    op.drop_table("customers")
