"""Add confirmation binding/invalidation fields, cart request_budget, and status uniqueness.

Revision ID: 0003_order_confirmations_and_lifecycle
Revises: 0002_supabase_rls_and_grants
Create Date: 2026-12-21
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0003_order_lifecycle"
down_revision = "0002_supabase_rls_and_grants"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("carts", sa.Column("request_budget", sa.Integer(), nullable=True))

    op.add_column("order_confirmations", sa.Column("token_hash", sa.String(length=64), nullable=False))
    op.add_column(
        "order_confirmations",
        sa.Column(
            "cart_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("carts.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "order_confirmations",
        sa.Column("cart_version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "order_confirmations",
        sa.Column("restaurant_id", sa.String(length=16), nullable=False, server_default=""),
    )
    op.add_column("order_confirmations", sa.Column("effective_budget", sa.Integer(), nullable=True))
    op.add_column(
        "order_confirmations",
        sa.Column("eta_minutes", sa.Integer(), nullable=False, server_default="30"),
    )
    op.add_column(
        "order_confirmations",
        sa.Column("delivery_address", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "order_confirmations",
        sa.Column("high_value_authorized_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "order_confirmations",
        sa.Column("invalidated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "order_confirmations",
        sa.Column("invalidation_reason", sa.String(length=128), nullable=True),
    )
    op.create_index(
        "ix_order_confirmations_token_hash",
        "order_confirmations",
        ["token_hash"],
        unique=True,
    )

    op.add_column(
        "orders",
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "orders",
        sa.Column("cancellation_reason", sa.Text(), nullable=True),
    )

    op.create_unique_constraint(
        "uq_order_status_events_order_status",
        "order_status_events",
        ["order_id", "status"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_order_status_events_order_status", "order_status_events", type_="unique")
    op.drop_column("orders", "cancellation_reason")
    op.drop_column("orders", "cancelled_at")
    op.drop_index("ix_order_confirmations_token_hash", table_name="order_confirmations")
    op.drop_column("order_confirmations", "invalidation_reason")
    op.drop_column("order_confirmations", "invalidated_at")
    op.drop_column("order_confirmations", "high_value_authorized_at")
    op.drop_column("order_confirmations", "delivery_address")
    op.drop_column("order_confirmations", "eta_minutes")
    op.drop_column("order_confirmations", "effective_budget")
    op.drop_column("order_confirmations", "restaurant_id")
    op.drop_column("order_confirmations", "cart_version")
    op.drop_column("order_confirmations", "cart_id")
    op.drop_column("order_confirmations", "token_hash")
    op.drop_column("carts", "request_budget")
