"""Marketing M2: community development.

Idempotent. Creates communities, community_member_counts, community_activities,
community_guidelines and community_contacts.

On databases whose policy matrix is already seeded it grants:
  super_admin, head_of_marketing, community_manager: community:read, community:manage, community:contacts
  marketing_manager, social_media_manager, growth_analyst: community:read
and updates the community_manager role description.
"""
import sqlalchemy as sa
from alembic import op

revision = "20261223_marketing_community"
down_revision = "20261222_marketing_campaigns"
branch_labels = None
depends_on = None

ALL = ("community:read", "community:manage", "community:contacts")
GRANTS = {
    "super_admin": ALL,
    "head_of_marketing": ALL,
    "community_manager": ALL,
    "marketing_manager": ("community:read",),
    "social_media_manager": ("community:read",),
    "growth_analyst": ("community:read",),
}
COMMUNITY_MANAGER = "Marketing: online communities, engagement activities, guidelines and the relationship log"


def _user_fk(table, column):
    return sa.ForeignKey("users.id", ondelete="SET NULL", name=f"fk_{table}_{column}")


def _community_fk(table, ondelete):
    return sa.ForeignKey("communities.id", ondelete=ondelete, name=f"fk_{table}_community")


def upgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "communities" not in tables:
        op.create_table(
            "communities",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("code", sa.String(40), nullable=False),
            sa.Column("name", sa.String(160), nullable=False),
            sa.Column("platform", sa.String(20), nullable=False),
            sa.Column("join_url", sa.String(500), nullable=True),
            sa.Column("description", sa.String(1000), nullable=True),
            sa.Column("owner_id", sa.Integer, _user_fk("communities", "owner"), nullable=True),
            sa.Column("status", sa.String(10), nullable=False, server_default="active"),
            sa.Column("created_by", sa.Integer, _user_fk("communities", "created_by"), nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("code", name="uq_communities_code"),
        )
    if "community_member_counts" not in tables:
        op.create_table(
            "community_member_counts",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("community_id", sa.Integer, _community_fk("community_member_counts", "CASCADE"), nullable=False),
            sa.Column("members", sa.Integer, nullable=False),
            sa.Column("as_of", sa.Date, nullable=False),
            sa.Column("entered_by", sa.Integer, _user_fk("community_member_counts", "entered_by"), nullable=True),
            sa.Column("entered_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_community_member_counts_community_id", "community_member_counts", ["community_id"])
    if "community_activities" not in tables:
        op.create_table(
            "community_activities",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("code", sa.String(40), nullable=False),
            sa.Column("community_id", sa.Integer, _community_fk("community_activities", "SET NULL"), nullable=True),
            sa.Column("kind", sa.String(16), nullable=False),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("host", sa.String(120), nullable=True),
            sa.Column("starts_on", sa.Date, nullable=False),
            sa.Column("ends_on", sa.Date, nullable=True),
            sa.Column("status", sa.String(10), nullable=False, server_default="planned"),
            sa.Column("attendance", sa.Integer, nullable=True),
            sa.Column("created_by", sa.Integer, _user_fk("community_activities", "created_by"), nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("code", name="uq_community_activities_code"),
        )
        op.create_index("ix_community_activities_starts_on", "community_activities", ["starts_on"])
    if "community_guidelines" not in tables:
        op.create_table(
            "community_guidelines",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("version", sa.Integer, nullable=False),
            sa.Column("body", sa.Text, nullable=False),
            sa.Column("change_note", sa.String(500), nullable=True),
            sa.Column("status", sa.String(12), nullable=False, server_default="draft"),
            sa.Column("edited_by", sa.Integer, _user_fk("community_guidelines", "edited_by"), nullable=True),
            sa.Column("approved_by", sa.Integer, _user_fk("community_guidelines", "approved_by"), nullable=True),
            sa.Column("approved_at", sa.DateTime, nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("version", name="uq_community_guidelines_version"),
        )
    if "community_contacts" not in tables:
        op.create_table(
            "community_contacts",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("community_id", sa.Integer, _community_fk("community_contacts", "SET NULL"), nullable=True),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("relation", sa.String(16), nullable=False),
            sa.Column("notes", sa.String(2000), nullable=True),
            sa.Column("last_contacted_on", sa.Date, nullable=True),
            sa.Column("created_by", sa.Integer, _user_fk("community_contacts", "created_by"), nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        )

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
    if "community_manager" in present_roles:
        bind.execute(sa.text("UPDATE rbac_roles SET description = :d WHERE name = 'community_manager'"),
                     {"d": COMMUNITY_MANAGER})


def downgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "rbac_role_permissions" in tables:
        bind.execute(sa.text("DELETE FROM rbac_role_permissions WHERE permission IN "
                             "('community:read', 'community:manage', 'community:contacts')"))
    for table in ("community_contacts", "community_guidelines", "community_activities", "community_member_counts",
                  "communities"):
        if table in tables:
            op.drop_table(table)
