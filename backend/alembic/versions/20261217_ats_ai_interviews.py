"""ATS written AI interviews.

Idempotent. Creates ai_interviews, adds companies.ai_interviews_enabled (off for
every existing company) and jobs.ai_interview (no setup until an employer adds one).
"""
import sqlalchemy as sa
from alembic import op

revision = "20261217_ats_ai_interviews"
down_revision = "20261216_ats_offers"
branch_labels = None
depends_on = None


def _columns(bind, table):
    return {c["name"] for c in sa.inspect(bind).get_columns(table)}


def upgrade():
    bind = op.get_bind()
    if "ai_interviews" not in set(sa.inspect(bind).get_table_names()):
        op.create_table(
            "ai_interviews",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False),
            sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
            sa.Column("stage_id", sa.Integer(), sa.ForeignKey("interview_stages.id", ondelete="SET NULL"), nullable=True),
            sa.Column("status", sa.String(12), nullable=False),
            sa.Column("questions", sa.JSON(), nullable=False),
            sa.Column("look_for", sa.JSON(), nullable=False),
            sa.Column("follow_ups", sa.Boolean(), nullable=False),
            sa.Column("answers", sa.JSON(), nullable=False),
            sa.Column("summary", sa.JSON(), nullable=True),
            sa.Column("summary_status", sa.String(12), nullable=False),
            sa.Column("deadline_at", sa.DateTime(), nullable=False),
            sa.Column("reminded_at", sa.DateTime(), nullable=True),
            sa.Column("sent_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("sent_at", sa.DateTime(), nullable=False),
            sa.Column("consent_at", sa.DateTime(), nullable=True),
            sa.Column("completed_at", sa.DateTime(), nullable=True),
            sa.Column("opted_out_at", sa.DateTime(), nullable=True),
            sa.Column("closed_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("closed_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        for col in ("application_id", "job_id", "status", "deadline_at"):
            op.create_index(f"ix_ai_interviews_{col}", "ai_interviews", [col])
    if "ai_interviews_enabled" not in _columns(bind, "companies"):
        op.add_column("companies", sa.Column("ai_interviews_enabled", sa.Boolean(), nullable=False,
                                             server_default=sa.false()))
    if "ai_interview" not in _columns(bind, "jobs"):
        op.add_column("jobs", sa.Column("ai_interview", sa.JSON(), nullable=True))


def downgrade():
    bind = op.get_bind()
    if "ai_interview" in _columns(bind, "jobs"):
        op.drop_column("jobs", "ai_interview")
    if "ai_interviews_enabled" in _columns(bind, "companies"):
        op.drop_column("companies", "ai_interviews_enabled")
    if "ai_interviews" in set(sa.inspect(bind).get_table_names()):
        op.drop_table("ai_interviews")
