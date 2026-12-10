"""Marketing M5: growth and performance.

Idempotent. Adds users.last_active_on (the last day an account used Baalebos, kept
as a date only) and creates user_feedback (one rating per account per month).
No new permissions: the Performance tab uses growth:read.
"""
import sqlalchemy as sa
from alembic import op

revision = "20261226_marketing_growth"
down_revision = "20261225_marketing_partnerships"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())

    if "users" in tables and "last_active_on" not in {c["name"] for c in insp.get_columns("users")}:
        op.add_column("users", sa.Column("last_active_on", sa.Date(), nullable=True))
        op.create_index("ix_users_last_active_on", "users", ["last_active_on"])

    if "user_feedback" not in tables:
        op.create_table(
            "user_feedback",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE", name="fk_user_feedback_user"), nullable=False),
            sa.Column("month", sa.String(7), nullable=False),
            sa.Column("rating", sa.Integer(), nullable=False),
            sa.Column("comment", sa.String(1000), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("user_id", "month", name="uq_user_feedback_user_month"),
        )
        op.create_index("ix_user_feedback_user_id", "user_feedback", ["user_id"])
        op.create_index("ix_user_feedback_month", "user_feedback", ["month"])


def downgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())
    if "user_feedback" in tables:
        op.drop_table("user_feedback")
    if "users" in tables and "last_active_on" in {c["name"] for c in insp.get_columns("users")}:
        if "ix_users_last_active_on" in {i["name"] for i in insp.get_indexes("users")}:
            op.drop_index("ix_users_last_active_on", table_name="users")
        with op.batch_alter_table("users") as batch:
            batch.drop_column("last_active_on")
