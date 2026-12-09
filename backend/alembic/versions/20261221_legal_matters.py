"""Legal matters (Team console > Legal matters).

Idempotent. Creates legal_matters, legal_matter_files and legal_matter_events.

On databases whose policy matrix is already seeded it adds:
  super_admin, general_counsel: matters:read, matters:manage, matters:admin
  legal_counsel: matters:read, matters:manage
  privacy_officer, compliance_officer: matters:read
legal_viewer gets nothing (matters can include disputes).
"""
import sqlalchemy as sa
from alembic import op

revision = "20261221_legal_matters"
down_revision = "20261220_privacy_requests"
branch_labels = None
depends_on = None

NEW_PERMISSIONS = ("matters:read", "matters:manage", "matters:admin")
GRANTS = {
    "super_admin": NEW_PERMISSIONS,
    "general_counsel": NEW_PERMISSIONS,
    "legal_counsel": ("matters:read", "matters:manage"),
    "privacy_officer": ("matters:read",),
    "compliance_officer": ("matters:read",),
}


def _user_fk(table, column):
    return sa.ForeignKey("users.id", ondelete="SET NULL", name=f"fk_{table}_{column}")


def upgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "legal_matters" not in tables:
        op.create_table(
            "legal_matters",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("kind", sa.String(24), nullable=False),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("counterparty", sa.String(200), nullable=True),
            sa.Column("priority", sa.String(10), nullable=False, server_default="normal"),
            sa.Column("status", sa.String(20), nullable=False, server_default="open"),
            sa.Column("assignee_id", sa.Integer, _user_fk("legal_matters", "assignee"), nullable=True),
            sa.Column("due_on", sa.Date, nullable=True),
            sa.Column("legal_hold", sa.Boolean, nullable=False, server_default=sa.false()),
            sa.Column("outcome_note", sa.String(2000), nullable=True),
            sa.Column("closed_at", sa.DateTime, nullable=True),
            sa.Column("created_by", sa.Integer, _user_fk("legal_matters", "created_by"), nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_legal_matters_assignee_id", "legal_matters", ["assignee_id"])
        op.create_index("ix_legal_matters_status_due", "legal_matters", ["status", "due_on"])
    if "legal_matter_files" not in tables:
        op.create_table(
            "legal_matter_files",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("matter_id", sa.Integer, sa.ForeignKey("legal_matters.id", ondelete="CASCADE",
                                                             name="fk_legal_matter_files_matter"), nullable=False),
            sa.Column("filename", sa.String(200), nullable=False),
            sa.Column("content_type", sa.String(100), nullable=False),
            sa.Column("size_bytes", sa.Integer, nullable=False),
            sa.Column("sha256", sa.String(64), nullable=False),
            sa.Column("storage_key", sa.String(300), nullable=True),
            sa.Column("content", sa.LargeBinary, nullable=True),
            sa.Column("uploaded_by", sa.Integer, _user_fk("legal_matter_files", "uploaded_by"), nullable=True),
            sa.Column("uploaded_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column("download_count", sa.Integer, nullable=False, server_default="0"),
        )
        op.create_index("ix_legal_matter_files_matter_id", "legal_matter_files", ["matter_id"])
    if "legal_matter_events" not in tables:
        op.create_table(
            "legal_matter_events",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("matter_id", sa.Integer, sa.ForeignKey("legal_matters.id", ondelete="CASCADE",
                                                             name="fk_legal_matter_events_matter"), nullable=False),
            sa.Column("at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column("user_id", sa.Integer, _user_fk("legal_matter_events", "user"), nullable=True),
            sa.Column("action", sa.String(30), nullable=False),
            sa.Column("note", sa.Text, nullable=True),
        )
        op.create_index("ix_legal_matter_events_matter_id", "legal_matter_events", ["matter_id"])

    if not {"rbac_roles", "rbac_role_permissions"} <= tables:
        return
    present_roles = {r[0] for r in bind.execute(sa.text("SELECT name FROM rbac_roles"))}
    if not present_roles:
        return          # matrix seeded from code (which includes these permissions) on first use
    present = {(r[0], r[1]) for r in bind.execute(sa.text("SELECT role, permission FROM rbac_role_permissions"))}
    perms = sa.table("rbac_role_permissions", sa.column("role"), sa.column("permission"))
    for role, permissions in GRANTS.items():
        if role not in present_roles:
            continue
        for permission in permissions:
            if (role, permission) not in present:
                bind.execute(perms.insert().values(role=role, permission=permission))
                present.add((role, permission))


def downgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if {"rbac_roles", "rbac_role_permissions"} <= tables:
        bind.execute(sa.text("DELETE FROM rbac_role_permissions WHERE permission IN "
                             "('matters:read', 'matters:manage', 'matters:admin')"))
    for table in ("legal_matter_events", "legal_matter_files", "legal_matters"):
        if table in tables:
            op.drop_table(table)
