"""Phase 2: DB Concurrency Unique Constraint, Approval Content Hash/Idempotency, and Multilingual FTS Index.

Revision ID: 0006_phase2_integrity_locks
Revises: 0005_channels_webhooks_rls
Create Date: 2026-12-12
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0006_phase2_integrity_locks"
down_revision: Union[str, None] = "0005_channels_webhooks_rls"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Prevent duplicate round numbers on concurrent negotiation offer submissions
    op.create_unique_constraint(
        "uq_neg_rounds_session_round_num",
        "negotiation_rounds",
        ["session_id", "round_number"],
    )

    # 2. Cryptographic content binding + idempotency key on approval_requests
    op.add_column(
        "approval_requests",
        sa.Column("content_sha256", sa.String(64), nullable=True),
    )
    op.add_column(
        "approval_requests",
        sa.Column("idempotency_key", sa.String(128), nullable=True),
    )
    op.execute(
        """
        CREATE UNIQUE INDEX uq_approvals_org_idempotency
        ON approval_requests (organization_id, idempotency_key)
        WHERE idempotency_key IS NOT NULL;
        """
    )

    # 3. Multilingual ('simple') GIN Full-Text Search index for Arabic + English KB retrieval
    op.execute(
        "CREATE INDEX ix_doc_chunks_fts_simple ON document_chunks USING GIN (to_tsvector('simple', content));"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_doc_chunks_fts_simple;")
    op.execute("DROP INDEX IF EXISTS uq_approvals_org_idempotency;")
    op.drop_column("approval_requests", "idempotency_key")
    op.drop_column("approval_requests", "content_sha256")
    op.drop_constraint("uq_neg_rounds_session_round_num", "negotiation_rounds", type_="unique")
