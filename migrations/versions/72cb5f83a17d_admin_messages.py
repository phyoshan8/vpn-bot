"""Keep message audit and delivery exclusions separate from entitlement data."""

import sqlalchemy as sa
from alembic import op

revision = "72cb5f83a17d"
down_revision = "c875e712ac01"


def upgrade():
    existing = sa.inspect(op.get_bind())
    if not existing.has_table("message_exclusions"):
        op.create_table(
            "message_exclusions",
            sa.Column("customer_id", sa.Integer, sa.ForeignKey("customers.id"), primary_key=True),
            sa.Column("reason", sa.String(32), nullable=False),
            sa.Column("created_at", sa.DateTime, nullable=False),
        )
    if not existing.has_table("admin_messages"):
        op.create_table(
            "admin_messages",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("idempotency_key", sa.String(36), unique=True, nullable=False),
            sa.Column("admin_id", sa.Integer, nullable=False),
            sa.Column("created_at", sa.DateTime, nullable=False),
            sa.Column("target_type", sa.String(16), nullable=False),
            sa.Column("target", sa.String(32), nullable=False),
            sa.Column("body", sa.Text, nullable=False),
            sa.Column("previewed", sa.Integer, nullable=False),
            sa.Column("resolved", sa.Integer, nullable=False),
            sa.Column("excluded", sa.Integer, nullable=False),
            sa.Column("status", sa.String(16), nullable=False),
        )
    if not existing.has_table("message_receipts"):
        op.create_table(
            "message_receipts",
            sa.Column("send_id", sa.Integer, sa.ForeignKey("admin_messages.id"), primary_key=True),
            sa.Column("customer_id", sa.Integer, sa.ForeignKey("customers.id"), primary_key=True),
            sa.Column("status", sa.String(16), nullable=False),
            sa.Column("telegram_message_id", sa.Integer),
            sa.Column("error_code", sa.String(32)),
        )


def downgrade():
    raise RuntimeError("Retain message history, duplicate protection and exclusions on rollback")
