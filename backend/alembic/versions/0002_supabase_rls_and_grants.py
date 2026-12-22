"""Enable Row Level Security and revoke public/anon/authenticated grants.

Revision ID: 0002_supabase_rls_and_grants
Revises: 0001_initial_schema
Create Date: 2026-12-21
"""

from __future__ import annotations

from alembic import op

revision = "0002_supabase_rls_and_grants"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None

ALL_TABLES = (
    "alembic_version",
    "users",
    "user_profiles",
    "addresses",
    "restaurants",
    "dishes",
    "carts",
    "cart_items",
    "order_confirmations",
    "orders",
    "order_items",
    "order_status_events",
)


def upgrade() -> None:
    for table in ALL_TABLES:
        op.execute(f'ALTER TABLE "public"."{table}" ENABLE ROW LEVEL SECURITY;')
        op.execute(f'REVOKE ALL ON TABLE "public"."{table}" FROM PUBLIC;')

    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
                REVOKE ALL ON ALL TABLES IN SCHEMA public FROM anon;
                REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM anon;
                REVOKE USAGE ON SCHEMA public FROM anon;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                REVOKE ALL ON ALL TABLES IN SCHEMA public FROM authenticated;
                REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM authenticated;
                REVOKE USAGE ON SCHEMA public FROM authenticated;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    for table in ALL_TABLES:
        op.execute(f'ALTER TABLE "public"."{table}" DISABLE ROW LEVEL SECURITY;')
