"""Interview plans: departments, offices, interview stages; job status and details; application stage.

Existing employer jobs become "open" (or "closed" if already inactive) with the
default plan, and their applications are placed in the matching stage on first
use (services/job_plan.ensure_plan), so this migration only adds structure (idempotent).
"""
import sqlalchemy as sa
from alembic import op

revision = "20261211_job_stages"
down_revision = "20261210_company_workspace"
branch_labels = None
depends_on = None


def _columns(bind, table):
    return {c["name"] for c in sa.inspect(bind).get_columns(table)}


def upgrade():
    from backend.app.models.company import Department, InterviewStage, Office
    bind = op.get_bind()
    for model in (Department, Office, InterviewStage):
        model.__table__.create(bind, checkfirst=True)
    if "default_stages" not in _columns(bind, "companies"):
        with op.batch_alter_table("companies") as batch:
            batch.add_column(sa.Column("default_stages", sa.JSON(), nullable=True))
    jobs = _columns(bind, "jobs")
    with op.batch_alter_table("jobs") as batch:
        if "job_status" not in jobs:
            batch.add_column(sa.Column("job_status", sa.String(10), nullable=True))
        if "department_id" not in jobs:
            batch.add_column(sa.Column("department_id", sa.Integer(), nullable=True))
            batch.create_foreign_key("fk_jobs_department_id", "departments", ["department_id"], ["id"], ondelete="SET NULL")
        if "office_id" not in jobs:
            batch.add_column(sa.Column("office_id", sa.Integer(), nullable=True))
            batch.create_foreign_key("fk_jobs_office_id", "offices", ["office_id"], ["id"], ondelete="SET NULL")
        if "openings" not in jobs:
            batch.add_column(sa.Column("openings", sa.Integer(), nullable=True))
    if "stage_id" not in _columns(bind, "applications"):
        with op.batch_alter_table("applications") as batch:
            batch.add_column(sa.Column("stage_id", sa.Integer(), nullable=True))
            batch.create_foreign_key("fk_applications_stage_id", "interview_stages", ["stage_id"], ["id"], ondelete="SET NULL")
            batch.create_index("ix_applications_stage_id", ["stage_id"])
    # Employer jobs' status from today's visibility; their plans are created on first use.
    bind.execute(sa.text("UPDATE jobs SET job_status = CASE WHEN is_active THEN 'open' ELSE 'closed' END "
                         "WHERE posted_by_hr = :yes AND job_status IS NULL"), {"yes": True})


def downgrade():
    bind = op.get_bind()
    if "stage_id" in _columns(bind, "applications"):
        with op.batch_alter_table("applications") as batch:
            batch.drop_index("ix_applications_stage_id")
            batch.drop_constraint("fk_applications_stage_id", type_="foreignkey")
            batch.drop_column("stage_id")
    jobs = _columns(bind, "jobs")
    with op.batch_alter_table("jobs") as batch:
        if "office_id" in jobs:
            batch.drop_constraint("fk_jobs_office_id", type_="foreignkey")
            batch.drop_column("office_id")
        if "department_id" in jobs:
            batch.drop_constraint("fk_jobs_department_id", type_="foreignkey")
            batch.drop_column("department_id")
        for name in ("openings", "job_status"):
            if name in jobs:
                batch.drop_column(name)
    if "default_stages" in _columns(bind, "companies"):
        with op.batch_alter_table("companies") as batch:
            batch.drop_column("default_stages")
    tables = sa.inspect(bind).get_table_names()
    for name in ("interview_stages", "offices", "departments"):
        if name in tables:
            op.drop_table(name)
