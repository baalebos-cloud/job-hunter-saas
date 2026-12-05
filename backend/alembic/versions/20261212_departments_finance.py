"""Staff departments and finance roles.

Idempotent. Adds users.staff_department and staff_invitations.department, and on
databases whose policy matrix is already seeded: the finance_manager and
finance_analyst roles, and the finance permissions for super_admin.
Existing staff keep their roles; their department defaults to their role's
usual one (services/departments.py) until an admin chooses another.
"""
import sqlalchemy as sa
from alembic import op

revision = "20261212_departments_finance"
down_revision = "20261211_job_stages"
branch_labels = None
depends_on = None

ROLES = {
    "finance_manager": ("Finance: revenue, subscriptions and the accounts behind payment problems",
                        ["finance:read", "finance:customers", "reports:read"]),
    "finance_analyst": ("Finance: revenue and subscription totals (no personal data)", ["finance:read"]),
}


def _columns(bind, table):
    return {c["name"] for c in sa.inspect(bind).get_columns(table)}


def upgrade():
    bind = op.get_bind()
    if "staff_department" not in _columns(bind, "users"):
        with op.batch_alter_table("users") as batch:
            batch.add_column(sa.Column("staff_department", sa.String(30), nullable=True))
    if "department" not in _columns(bind, "staff_invitations"):
        with op.batch_alter_table("staff_invitations") as batch:
            batch.add_column(sa.Column("department", sa.String(30), nullable=True))
    tables = set(sa.inspect(bind).get_table_names())
    if not {"rbac_roles", "rbac_role_permissions"} <= tables:
        return
    present_roles = {r[0] for r in bind.execute(sa.text("SELECT name FROM rbac_roles"))}
    if not present_roles:
        return          # matrix seeded from code (which includes the finance roles) on first use
    present = {(r[0], r[1]) for r in bind.execute(sa.text("SELECT role, permission FROM rbac_role_permissions"))}
    roles = sa.table("rbac_roles", sa.column("name"), sa.column("description"), sa.column("is_system"))
    perms = sa.table("rbac_role_permissions", sa.column("role"), sa.column("permission"))
    for name, (description, permissions) in ROLES.items():
        if name not in present_roles:
            bind.execute(roles.insert().values(name=name, description=description, is_system=True))
            for permission in permissions:
                bind.execute(perms.insert().values(role=name, permission=permission))
    if "super_admin" in present_roles:
        for permission in ("finance:read", "finance:customers"):
            if ("super_admin", permission) not in present:
                bind.execute(perms.insert().values(role="super_admin", permission=permission))


def downgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "rbac_role_permissions" in tables:
        bind.execute(sa.text("DELETE FROM rbac_role_permissions WHERE role IN ('finance_manager', 'finance_analyst') "
                             "OR permission IN ('finance:read', 'finance:customers')"))
    if "rbac_roles" in tables:
        bind.execute(sa.text("DELETE FROM rbac_roles WHERE name IN ('finance_manager', 'finance_analyst')"))
    if "staff_department" in _columns(bind, "users"):
        with op.batch_alter_table("users") as batch:
            batch.drop_column("staff_department")
    if "department" in _columns(bind, "staff_invitations"):
        with op.batch_alter_table("staff_invitations") as batch:
            batch.drop_column("department")
