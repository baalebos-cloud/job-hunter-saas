"""ATS screening: must-have answers, declines with a 24-hour undo, rejection templates.

Idempotent. Adds to applications: screening, requirements, declined_at,
decline_reason, decline_email, decline_email_due_at (indexed),
decline_email_sent_at, decision_log; and companies.rejection_templates.
Existing rows stay NULL: older applications show no screening result.
"""
import sqlalchemy as sa
from alembic import op

revision = "20261214_ats_screening"
down_revision = "20261213_ats_readability"
branch_labels = None
depends_on = None

APPLICATION_COLUMNS = [
    ("screening", sa.JSON()), ("requirements", sa.JSON()), ("declined_at", sa.DateTime()),
    ("decline_reason", sa.String(20)), ("decline_email", sa.JSON()), ("decline_email_due_at", sa.DateTime()),
    ("decline_email_sent_at", sa.DateTime()), ("decision_log", sa.JSON()),
]
INDEX = "ix_applications_decline_email_due_at"


def _columns(bind, table):
    return {c["name"] for c in sa.inspect(bind).get_columns(table)}


def upgrade():
    bind = op.get_bind()
    present = _columns(bind, "applications")
    with op.batch_alter_table("applications") as batch:
        for name, kind in APPLICATION_COLUMNS:
            if name not in present:
                batch.add_column(sa.Column(name, kind, nullable=True))
    if INDEX not in {i["name"] for i in sa.inspect(bind).get_indexes("applications")}:
        op.create_index(INDEX, "applications", ["decline_email_due_at"])
    if "rejection_templates" not in _columns(bind, "companies"):
        with op.batch_alter_table("companies") as batch:
            batch.add_column(sa.Column("rejection_templates", sa.JSON(), nullable=True))


def downgrade():
    bind = op.get_bind()
    if "rejection_templates" in _columns(bind, "companies"):
        with op.batch_alter_table("companies") as batch:
            batch.drop_column("rejection_templates")
    if INDEX in {i["name"] for i in sa.inspect(bind).get_indexes("applications")}:
        op.drop_index(INDEX, table_name="applications")
    present = _columns(bind, "applications")
    with op.batch_alter_table("applications") as batch:
        for name, _ in reversed(APPLICATION_COLUMNS):
            if name in present:
                batch.drop_column(name)
