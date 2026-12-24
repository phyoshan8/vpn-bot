"""Extend existing subscriptions without rewriting historical keys."""

import sqlalchemy as sa
from alembic import op

revision = "b7e91c5a2d40"
down_revision = "72cb5f83a17d"


def upgrade():
    inspector = sa.inspect(op.get_bind())
    existing = {column["name"] for column in inspector.get_columns("subscriptions")}
    for name, kind in {
        "source": sa.String(16),
        "plan_name": sa.String(120),
        "note": sa.String(500),
        "created_by_admin": sa.BigInteger,
        "revoked_at": sa.DateTime,
        "revoked_by": sa.BigInteger,
        "last_resent_at": sa.DateTime,
        "traffic_limit_bytes": sa.BigInteger,
        "upload_bytes": sa.BigInteger,
        "download_bytes": sa.BigInteger,
        "last_online": sa.DateTime,
        "usage_at": sa.DateTime,
        "key_sync": sa.String(32),
        "provision_seed": sa.String(36),
    }.items():
        if name not in existing:
            op.add_column("subscriptions", sa.Column(name, kind, nullable=True))
    if not inspector.has_table("key_audit"):
        op.create_table(
            "key_audit",
            sa.Column("id", sa.Integer, primary_key=True, nullable=False),
            sa.Column("operation_id", sa.String(64), unique=True, nullable=False),
            sa.Column("admin_id", sa.BigInteger, nullable=False),
            sa.Column("created_at", sa.DateTime, nullable=False),
            sa.Column("action", sa.String(16), nullable=False),
            sa.Column("subscription_id", sa.Integer, sa.ForeignKey("subscriptions.id"), nullable=False),
            sa.Column("customer_id", sa.Integer, sa.ForeignKey("customers.id"), nullable=False),
            sa.Column("outcome", sa.String(32), nullable=False),
            sa.Column("before", sa.JSON, nullable=False),
            sa.Column("after", sa.JSON, nullable=False),
        )


def downgrade():
    raise RuntimeError("Keep key ownership, state and audit history on application rollback")
