"""Privacy request queue.

Idempotent. Creates privacy_requests and privacy_request_events. No permission
changes: the queue uses the existing privacy:manage permission.
"""
import sqlalchemy as sa
from alembic import op

revision = "20261220_privacy_requests"
down_revision = "20261219_compliance_register"
branch_labels = None
depends_on = None


def _user_fk(name):
    return sa.ForeignKey("users.id", ondelete="SET NULL", name=name)


def upgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "privacy_requests" not in tables:
        op.create_table(
            "privacy_requests",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("kind", sa.String(20), nullable=False),
            sa.Column("source", sa.String(10), nullable=False),
            sa.Column("status", sa.String(24), nullable=False),
            sa.Column("user_id", sa.Integer, _user_fk("fk_privacy_requests_user"), nullable=True),
            sa.Column("email", sa.String(255), nullable=True),
            sa.Column("email_masked", sa.String(255), nullable=True),
            sa.Column("subject_hash", sa.String(64), nullable=True),
            sa.Column("details", sa.Text, nullable=True),
            sa.Column("verify_token_hash", sa.String(64), nullable=True, unique=True),
            sa.Column("verify_expires_at", sa.DateTime, nullable=True),
            sa.Column("received_at", sa.DateTime, nullable=False),
            sa.Column("verified_at", sa.DateTime, nullable=True),
            sa.Column("due_on", sa.Date, nullable=True),
            sa.Column("extended_at", sa.DateTime, nullable=True),
            sa.Column("extension_reason", sa.String(500), nullable=True),
            sa.Column("owner_id", sa.Integer, _user_fk("fk_privacy_requests_owner"), nullable=True),
            sa.Column("outcome_note", sa.String(1000), nullable=True),
            sa.Column("closed_at", sa.DateTime, nullable=True),
            sa.Column("export_token_hash", sa.String(64), nullable=True, unique=True),
            sa.Column("export_expires_at", sa.DateTime, nullable=True),
            sa.Column("export_downloaded_at", sa.DateTime, nullable=True),
            sa.Column("reminded_7_for", sa.Date, nullable=True),
            sa.Column("reminded_2_for", sa.Date, nullable=True),
            sa.Column("created_by", sa.Integer, _user_fk("fk_privacy_requests_creator"), nullable=True),
        )
        op.create_index("ix_privacy_requests_user_id", "privacy_requests", ["user_id"])
        op.create_index("ix_privacy_requests_owner_id", "privacy_requests", ["owner_id"])
        op.create_index("ix_privacy_requests_subject_hash", "privacy_requests", ["subject_hash"])
        op.create_index("ix_privacy_requests_status_due", "privacy_requests", ["status", "due_on"])
    if "privacy_request_events" not in tables:
        op.create_table(
            "privacy_request_events",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("request_id", sa.Integer,
                      sa.ForeignKey("privacy_requests.id", ondelete="CASCADE", name="fk_privacy_request_events_request"),
                      nullable=False),
            sa.Column("at", sa.DateTime, nullable=False),
            sa.Column("user_id", sa.Integer, _user_fk("fk_privacy_request_events_user"), nullable=True),
            sa.Column("action", sa.String(30), nullable=False),
            sa.Column("note", sa.String(1000), nullable=True),
        )
        op.create_index("ix_privacy_request_events_request_id", "privacy_request_events", ["request_id"])


def downgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    for table in ("privacy_request_events", "privacy_requests"):
        if table in tables:
            op.drop_table(table)
