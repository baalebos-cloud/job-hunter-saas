"""Slack for staff: invite link, department channels, membership status.

Idempotent. Creates slack_settings, slack_channels and slack_memberships.

Revision ID: 20261229_slack_staff
Revises: 20261228_qa_department
"""
import sqlalchemy as sa
from alembic import op

revision = "20261229_slack_staff"
down_revision = "20261228_qa_department"
branch_labels = None
depends_on = None


def upgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "slack_settings" not in tables:
        op.create_table(
            "slack_settings",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("invite_link", sa.String(300), nullable=True),
            sa.Column("updated_by", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL",
                                                              name="fk_slack_settings_user"), nullable=True),
            sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        )
    if "slack_channels" not in tables:
        op.create_table(
            "slack_channels",
            sa.Column("department", sa.String(30), primary_key=True),
            sa.Column("channel_id", sa.String(20), nullable=False),
            sa.Column("channel_name", sa.String(80), nullable=False),
            sa.Column("is_private", sa.Integer, nullable=False, server_default="0"),
            sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        )
    if "slack_memberships" not in tables:
        op.create_table(
            "slack_memberships",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE",
                                                           name="fk_slack_memberships_user"), nullable=False),
            sa.Column("slack_user_id", sa.String(20), nullable=True),
            sa.Column("department", sa.String(30), nullable=True),
            sa.Column("channel_id", sa.String(20), nullable=True),
            sa.Column("status", sa.String(12), nullable=False, server_default="waiting"),
            sa.Column("detail", sa.String(200), nullable=True),
            sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("user_id", name="uq_slack_memberships_user"),
        )


def downgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    for table in ("slack_memberships", "slack_channels", "slack_settings"):
        if table in tables:
            op.drop_table(table)
