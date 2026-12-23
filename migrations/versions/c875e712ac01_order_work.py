"""Add durable provisioning and trial identities."""

import sqlalchemy as sa
from alembic import op

revision = "c875e712ac01"
down_revision = "52836ef6624a"


def upgrade():
    if not sa.inspect(op.get_bind()).has_table("order_work"):
        op.create_table(
            "order_work",
            sa.Column("order_id", sa.Integer(), sa.ForeignKey("orders.id"), primary_key=True),
            sa.Column("seed", sa.String(36), nullable=False),
            sa.Column("trial_key", sa.String(100), unique=True),
            sa.Column("lease", sa.String(36)),
            sa.Column("until", sa.DateTime()),
            sa.Column("message_id", sa.Integer()),
        )


def downgrade():
    raise RuntimeError("Retain order identities and trial receipts on rollback")
