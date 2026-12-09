"""Compliance register and feature sign-offs.

Idempotent. Creates compliance_items, compliance_changes and feature_signoffs.

On databases whose policy matrix is already seeded it adds the compliance:read,
compliance:manage and features:signoff permissions:
  super_admin, general_counsel, compliance_officer: all three
  privacy_officer: read and manage
  legal_counsel, legal_viewer: read
"""
import sqlalchemy as sa
from alembic import op

revision = "20261219_compliance_register"
down_revision = "20261218_legal_workflow"
branch_labels = None
depends_on = None

NEW_PERMISSIONS = ("compliance:read", "compliance:manage", "features:signoff")
GRANTS = {
    "super_admin": NEW_PERMISSIONS,
    "general_counsel": NEW_PERMISSIONS,
    "compliance_officer": NEW_PERMISSIONS,
    "privacy_officer": ("compliance:read", "compliance:manage"),
    "legal_counsel": ("compliance:read",),
    "legal_viewer": ("compliance:read",),
}
OFFICER = "Compliance: audit evidence, the compliance register, feature sign-offs and legal documents (read only)"
OFFICER_BEFORE = "Compliance: audit evidence, regulatory tracking and legal documents (read only)"


def _user_fk(name, column):
    return sa.ForeignKey("users.id", ondelete="SET NULL", name=f"fk_{name}_{column}")


def upgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "compliance_items" not in tables:
        op.create_table(
            "compliance_items",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("source", sa.String(300), nullable=True),
            sa.Column("owner_id", sa.Integer, _user_fk("compliance_items", "owner"), nullable=True),
            sa.Column("status", sa.String(16), nullable=False, server_default="not_assessed"),
            sa.Column("review_date", sa.Date, nullable=True),
            sa.Column("features", sa.JSON, nullable=False),
            sa.Column("notes", sa.Text, nullable=True),
            sa.Column("evidence", sa.JSON, nullable=False),
            sa.Column("reminded_14_for", sa.Date, nullable=True),
            sa.Column("reminded_3_for", sa.Date, nullable=True),
            sa.Column("created_by", sa.Integer, _user_fk("compliance_items", "created_by"), nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_compliance_items_owner_id", "compliance_items", ["owner_id"])
    if "compliance_changes" not in tables:
        op.create_table(
            "compliance_changes",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("item_id", sa.Integer, sa.ForeignKey("compliance_items.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Integer, _user_fk("compliance_changes", "user"), nullable=True),
            sa.Column("at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column("changes", sa.JSON, nullable=False),
        )
        op.create_index("ix_compliance_changes_item_id", "compliance_changes", ["item_id"])
    if "feature_signoffs" not in tables:
        op.create_table(
            "feature_signoffs",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("feature", sa.String(40), nullable=False),
            sa.Column("decision", sa.String(12), nullable=False),
            sa.Column("note", sa.String(1000), nullable=True),
            sa.Column("item_ids", sa.JSON, nullable=False),
            sa.Column("decided_by", sa.Integer, _user_fk("feature_signoffs", "user"), nullable=True),
            sa.Column("decided_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_feature_signoffs_feature", "feature_signoffs", ["feature", "id"])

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
    bind.execute(sa.text("UPDATE rbac_roles SET description = :d WHERE name = 'compliance_officer'"), {"d": OFFICER})


def downgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if {"rbac_roles", "rbac_role_permissions"} <= tables:
        bind.execute(sa.text("DELETE FROM rbac_role_permissions WHERE permission IN "
                             "('compliance:read', 'compliance:manage', 'features:signoff')"))
        bind.execute(sa.text("UPDATE rbac_roles SET description = :d WHERE name = 'compliance_officer'"),
                     {"d": OFFICER_BEFORE})
    for table in ("feature_signoffs", "compliance_changes", "compliance_items"):
        if table in tables:
            op.drop_table(table)
