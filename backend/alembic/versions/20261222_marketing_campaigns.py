"""Marketing M1: campaigns, content calendar, feature promotion, and the Marketing roles.

Idempotent. Creates marketing_campaigns, marketing_posts and marketing_features.

On databases whose policy matrix is already seeded it adds the roles
head_of_marketing, marketing_manager, community_manager, ambassador_lead,
partnerships_manager and growth_analyst, and grants:
  super_admin: marketing:read, marketing:manage, marketing:approve
  social_media_manager: marketing:read, marketing:manage
Existing staff keep their roles and departments.
"""
import sqlalchemy as sa
from alembic import op

revision = "20261222_marketing_campaigns"
down_revision = "20261221_legal_matters"
branch_labels = None
depends_on = None

NEW_PERMISSIONS = ("marketing:read", "marketing:manage", "marketing:approve")
ROLES = {
    "head_of_marketing": ("Head of Marketing: runs the Marketing department and approves campaigns and feature wording",
                          ["marketing:read", "marketing:manage", "marketing:approve", "analytics:read", "growth:read",
                           "campaigns:read", "content:read", "reports:read"]),
    "marketing_manager": ("Marketing: campaigns, the content calendar and feature promotion (no personal data)",
                          ["marketing:read", "marketing:manage", "analytics:read", "campaigns:read", "content:read"]),
    "community_manager": ("Marketing: online communities and engagement (no personal data)",
                          ["marketing:read", "content:read"]),
    "ambassador_lead": ("Marketing: the campus ambassador programme", ["marketing:read", "campaigns:read"]),
    "partnerships_manager": ("Marketing: partnerships and collaborations", ["marketing:read", "campaigns:read"]),
    "growth_analyst": ("Marketing: registrations, campaign results and growth reports, read only (no personal data)",
                       ["marketing:read", "analytics:read", "growth:read", "campaigns:read", "reports:read"]),
}
GRANTS = {
    "super_admin": NEW_PERMISSIONS,
    "social_media_manager": ("marketing:read", "marketing:manage"),
}


def _user_fk(table, column):
    return sa.ForeignKey("users.id", ondelete="SET NULL", name=f"fk_{table}_{column}")


def upgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "marketing_campaigns" not in tables:
        op.create_table(
            "marketing_campaigns",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("code", sa.String(40), nullable=False),
            sa.Column("name", sa.String(200), nullable=False),
            sa.Column("goal", sa.String(1000), nullable=True),
            sa.Column("channels", sa.String(200), nullable=False, server_default=""),
            sa.Column("starts_on", sa.Date, nullable=True),
            sa.Column("ends_on", sa.Date, nullable=True),
            sa.Column("owner_id", sa.Integer, _user_fk("marketing_campaigns", "owner"), nullable=True),
            sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
            sa.Column("review_note", sa.String(1000), nullable=True),
            sa.Column("approved_by", sa.Integer, _user_fk("marketing_campaigns", "approved_by"), nullable=True),
            sa.Column("approved_at", sa.DateTime, nullable=True),
            sa.Column("created_by", sa.Integer, _user_fk("marketing_campaigns", "created_by"), nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("code", name="uq_marketing_campaigns_code"),
        )
    if "marketing_posts" not in tables:
        op.create_table(
            "marketing_posts",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("day", sa.Date, nullable=False),
            sa.Column("channel", sa.String(20), nullable=False),
            sa.Column("text", sa.String(2000), nullable=False),
            sa.Column("campaign_id", sa.Integer, sa.ForeignKey("marketing_campaigns.id", ondelete="SET NULL",
                                                               name="fk_marketing_posts_campaign"), nullable=True),
            sa.Column("status", sa.String(10), nullable=False, server_default="planned"),
            sa.Column("post_url", sa.String(500), nullable=True),
            sa.Column("created_by", sa.Integer, _user_fk("marketing_posts", "created_by"), nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_marketing_posts_day", "marketing_posts", ["day"])
    if "marketing_features" not in tables:
        op.create_table(
            "marketing_features",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("wording", sa.String(2000), nullable=False),
            sa.Column("status", sa.String(10), nullable=False, server_default="draft"),
            sa.Column("approved_by", sa.Integer, _user_fk("marketing_features", "approved_by"), nullable=True),
            sa.Column("approved_at", sa.DateTime, nullable=True),
            sa.Column("last_promoted_on", sa.Date, nullable=True),
            sa.Column("created_by", sa.Integer, _user_fk("marketing_features", "created_by"), nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        )

    if not {"rbac_roles", "rbac_role_permissions"} <= tables:
        return
    present_roles = {r[0] for r in bind.execute(sa.text("SELECT name FROM rbac_roles"))}
    if not present_roles:
        return          # matrix seeded from code (which includes these roles) on first use
    present = {(r[0], r[1]) for r in bind.execute(sa.text("SELECT role, permission FROM rbac_role_permissions"))}
    roles = sa.table("rbac_roles", sa.column("name"), sa.column("description"), sa.column("is_system"))
    perms = sa.table("rbac_role_permissions", sa.column("role"), sa.column("permission"))
    for name, (description, permissions) in ROLES.items():
        if name not in present_roles:
            bind.execute(roles.insert().values(name=name, description=description, is_system=True))
            present_roles.add(name)
        for permission in permissions:
            if (name, permission) not in present:
                bind.execute(perms.insert().values(role=name, permission=permission))
                present.add((name, permission))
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
    names = ", ".join(f"'{n}'" for n in ROLES)
    if "rbac_role_permissions" in tables:
        bind.execute(sa.text(f"DELETE FROM rbac_role_permissions WHERE role IN ({names}) OR permission IN "
                             "('marketing:read', 'marketing:manage', 'marketing:approve')"))
    if "rbac_roles" in tables:
        bind.execute(sa.text(f"DELETE FROM rbac_roles WHERE name IN ({names})"))
    for table in ("marketing_posts", "marketing_features", "marketing_campaigns"):
        if table in tables:
            op.drop_table(table)
