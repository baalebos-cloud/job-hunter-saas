"""ATS offers and reports.

Idempotent. Creates offers, adds companies.offer_approval_required (off for every
existing company) and applications.source (NULL for applications sent before it
was recorded; reports show those as "Not recorded").
"""
import sqlalchemy as sa
from alembic import op

revision = "20261216_ats_offers"
down_revision = "20261215_ats_interviews"
branch_labels = None
depends_on = None


def _columns(bind, table):
    return {c["name"] for c in sa.inspect(bind).get_columns(table)}


def upgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "offers" not in tables:
        op.create_table(
            "offers",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False),
            sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(20), nullable=False),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("pay_amount", sa.Numeric(14, 2), nullable=False),
            sa.Column("currency", sa.String(3), nullable=False),
            sa.Column("pay_period", sa.String(10), nullable=False),
            sa.Column("start_date", sa.Date(), nullable=False),
            sa.Column("expires_on", sa.Date(), nullable=False),
            sa.Column("message", sa.Text(), nullable=True),
            sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("submitted_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("approved_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("approved_at", sa.DateTime(), nullable=True),
            sa.Column("sent_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("sent_at", sa.DateTime(), nullable=True),
            sa.Column("responded_at", sa.DateTime(), nullable=True),
            sa.Column("response_note", sa.Text(), nullable=True),
            sa.Column("closed_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("closed_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        for col in ("application_id", "job_id", "status"):
            op.create_index(f"ix_offers_{col}", "offers", [col])
    if "offer_approval_required" not in _columns(bind, "companies"):
        op.add_column("companies", sa.Column("offer_approval_required", sa.Boolean(), nullable=False,
                                             server_default=sa.false()))
    if "source" not in _columns(bind, "applications"):
        op.add_column("applications", sa.Column("source", sa.String(40), nullable=True))


def downgrade():
    bind = op.get_bind()
    if "source" in _columns(bind, "applications"):
        op.drop_column("applications", "source")
    if "offer_approval_required" in _columns(bind, "companies"):
        op.drop_column("companies", "offer_approval_required")
    if "offers" in set(sa.inspect(bind).get_table_names()):
        op.drop_table("offers")
