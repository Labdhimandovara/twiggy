"""Add persistent operation_records table for PostgreSQL-backed idempotency.

Revision ID: 0005_operation_records
Revises: 0004_agent_conversations
Create Date: 2026-12-22
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0005_operation_records"
down_revision = "0004_agent_conversations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "operation_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("operation_type", sa.String(length=64), nullable=False),
        sa.Column("operation_key", sa.String(length=160), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="IN_PROGRESS"),
        sa.Column("response_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint(
            "user_id",
            "operation_type",
            "operation_key",
            name="uq_operation_records_user_type_key",
        ),
    )
    op.create_index("ix_operation_records_user_id", "operation_records", ["user_id"])

    op.execute('ALTER TABLE "public"."operation_records" ENABLE ROW LEVEL SECURITY;')
    op.execute('REVOKE ALL ON TABLE "public"."operation_records" FROM PUBLIC;')
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
                REVOKE ALL ON ALL TABLES IN SCHEMA public FROM anon;
                REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM anon;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                REVOKE ALL ON ALL TABLES IN SCHEMA public FROM authenticated;
                REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM authenticated;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute('ALTER TABLE "public"."operation_records" DISABLE ROW LEVEL SECURITY;')
    op.drop_index("ix_operation_records_user_id", table_name="operation_records")
    op.drop_table("operation_records")
