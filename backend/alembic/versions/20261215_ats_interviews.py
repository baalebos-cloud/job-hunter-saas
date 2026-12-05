"""ATS interviews and scorecards.

Idempotent. Creates interviews, interview_panelists and scorecards, and adds
interview_stages.scorecard (the criteria interviewers rate). Existing stages keep
NULL until an employer sets criteria; a default set is used until then.
"""
import sqlalchemy as sa
from alembic import op

revision = "20261215_ats_interviews"
down_revision = "20261214_ats_screening"
branch_labels = None
depends_on = None


def _tables(bind):
    return set(sa.inspect(bind).get_table_names())


def upgrade():
    bind = op.get_bind()
    tables = _tables(bind)
    if "interviews" not in tables:
        op.create_table(
            "interviews",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("uid", sa.String(40), nullable=False, unique=True),
            sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False),
            sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
            sa.Column("stage_id", sa.Integer(), sa.ForeignKey("interview_stages.id", ondelete="SET NULL"), nullable=True),
            sa.Column("starts_at", sa.DateTime(), nullable=False),
            sa.Column("duration_minutes", sa.Integer(), nullable=False),
            sa.Column("timezone", sa.String(64), nullable=False),
            sa.Column("location_kind", sa.String(10), nullable=False),
            sa.Column("location", sa.String(300), nullable=True),
            sa.Column("message", sa.Text(), nullable=True),
            sa.Column("status", sa.String(12), nullable=False),
            sa.Column("sequence", sa.Integer(), nullable=False),
            sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        for col in ("application_id", "job_id", "stage_id", "starts_at"):
            op.create_index(f"ix_interviews_{col}", "interviews", [col])
    if "interview_panelists" not in tables:
        op.create_table(
            "interview_panelists",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("interview_id", sa.Integer(), sa.ForeignKey("interviews.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.UniqueConstraint("interview_id", "user_id", name="uq_interview_panelist"),
        )
        op.create_index("ix_interview_panelists_interview_id", "interview_panelists", ["interview_id"])
        op.create_index("ix_interview_panelists_user_id", "interview_panelists", ["user_id"])
    if "scorecards" not in tables:
        op.create_table(
            "scorecards",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("interview_id", sa.Integer(), sa.ForeignKey("interviews.id", ondelete="CASCADE"), nullable=False),
            sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("ratings", sa.JSON(), nullable=False),
            sa.Column("criteria", sa.JSON(), nullable=False),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("recommendation", sa.String(12), nullable=False),
            sa.Column("submitted_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("interview_id", "user_id", name="uq_scorecard_interviewer"),
        )
        for col in ("interview_id", "application_id", "user_id"):
            op.create_index(f"ix_scorecards_{col}", "scorecards", [col])
    if "scorecard" not in {c["name"] for c in sa.inspect(bind).get_columns("interview_stages")}:
        with op.batch_alter_table("interview_stages") as batch:
            batch.add_column(sa.Column("scorecard", sa.JSON(), nullable=True))


def downgrade():
    bind = op.get_bind()
    if "scorecard" in {c["name"] for c in sa.inspect(bind).get_columns("interview_stages")}:
        with op.batch_alter_table("interview_stages") as batch:
            batch.drop_column("scorecard")
    tables = _tables(bind)
    for name in ("scorecards", "interview_panelists", "interviews"):
        if name in tables:
            op.drop_table(name)
