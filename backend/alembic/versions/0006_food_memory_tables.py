"""Add user_favorites and user_food_preferences tables for Phase 7D Food Memory.

Revision ID: 0006_food_memory_tables
Revises: 0005_operation_records
Create Date: 2026-12-23
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0006_food_memory_tables"
down_revision = "0005_operation_records"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_favorites",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("item_type", sa.String(length=24), nullable=False),
        sa.Column("item_id", sa.String(length=16), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("item_type IN ('dish', 'restaurant')", name="ck_user_favorites_item_type"),
        sa.UniqueConstraint(
            "user_id",
            "item_type",
            "item_id",
            name="uq_user_favorites_user_type_item",
        ),
    )
    op.create_index("ix_user_favorites_user_id", "user_favorites", ["user_id"])

    op.create_table(
        "user_food_preferences",
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("favorite_cuisines", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("preferred_spice_level", sa.Integer(), nullable=True),
        sa.Column("recent_preferences", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("notes", sa.String(length=300), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "preferred_spice_level IS NULL OR (preferred_spice_level >= 0 AND preferred_spice_level <= 5)",
            name="ck_user_food_preferences_spice",
        ),
    )

    for tbl in ("user_favorites", "user_food_preferences"):
        op.execute(f'ALTER TABLE "public"."{tbl}" ENABLE ROW LEVEL SECURITY;')
        op.execute(f'REVOKE ALL ON TABLE "public"."{tbl}" FROM PUBLIC;')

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
    for tbl in ("user_food_preferences", "user_favorites"):
        op.execute(f'ALTER TABLE "public"."{tbl}" DISABLE ROW LEVEL SECURITY;')
    op.drop_table("user_food_preferences")
    op.drop_index("ix_user_favorites_user_id", table_name="user_favorites")
    op.drop_table("user_favorites")
