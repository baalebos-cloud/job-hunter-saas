"""ATS readability check on every resume upload.

Idempotent. Adds profile_resumes.ats_check (the report for the resume kept on
the profile) and applications.readability (score, grade and issue labels of the
resume sent, shown to the employer). Both hold no resume text. Existing rows
stay NULL: a profile resume is checked the next time it is opened.
"""
import sqlalchemy as sa
from alembic import op

revision = "20261213_ats_readability"
down_revision = "20261212_departments_finance"
branch_labels = None
depends_on = None


def _columns(bind, table):
    return {c["name"] for c in sa.inspect(bind).get_columns(table)}


def upgrade():
    bind = op.get_bind()
    if "ats_check" not in _columns(bind, "profile_resumes"):
        with op.batch_alter_table("profile_resumes") as batch:
            batch.add_column(sa.Column("ats_check", sa.JSON(), nullable=True))
    if "readability" not in _columns(bind, "applications"):
        with op.batch_alter_table("applications") as batch:
            batch.add_column(sa.Column("readability", sa.JSON(), nullable=True))


def downgrade():
    bind = op.get_bind()
    if "readability" in _columns(bind, "applications"):
        with op.batch_alter_table("applications") as batch:
            batch.drop_column("readability")
    if "ats_check" in _columns(bind, "profile_resumes"):
        with op.batch_alter_table("profile_resumes") as batch:
            batch.drop_column("ats_check")
