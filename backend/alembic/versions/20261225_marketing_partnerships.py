"""Marketing M4: partnerships and collaborations.

Idempotent. Creates partners and partner_events.

On databases whose policy matrix is already seeded it grants:
  super_admin, head_of_marketing, partnerships_manager: partners:read, partners:manage
  marketing_manager, growth_analyst: partners:read
and updates the partnerships_manager role description.
"""
import sqlalchemy as sa
from alembic import op

revision = "20261225_marketing_partnerships"
down_revision = "20261224_marketing_ambassadors"
branch_labels = None
depends_on = None

ALL = ("partners:read", "partners:manage")
GRANTS = {
    "super_admin": ALL,
    "head_of_marketing": ALL,
    "partnerships_manager": ALL,
    "marketing_manager": ("partners:read",),
    "growth_analyst": ("partners:read",),
}
PARTNERSHIPS_MANAGER = "Marketing: the partner pipeline, follow-ups, agreements sent to Legal and joint campaigns"
PREVIOUS_DESCRIPTION = "Marketing: partnerships and collaborations"


def _user_fk(table, column):
    return sa.ForeignKey("users.id", ondelete="SET NULL", name=f"fk_{table}_{column}")


def upgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "partners" not in tables:
        op.create_table(
            "partners",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("code", sa.String(40), nullable=False, unique=True),
            sa.Column("name", sa.String(160), nullable=False),
            sa.Column("kind", sa.String(20), nullable=False),
            sa.Column("stage", sa.String(12), nullable=False, server_default="prospect"),
            sa.Column("summary", sa.String(1000), nullable=True),
            sa.Column("owner_id", sa.Integer, _user_fk("partners", "owner"), nullable=True),
            sa.Column("next_follow_up", sa.Date, nullable=True),
            sa.Column("contact_name", sa.String(120), nullable=True),
            sa.Column("contact_email", sa.String(254), nullable=True),
            sa.Column("contact_phone", sa.String(40), nullable=True),
            sa.Column("legal_matter_id", sa.Integer,
                      sa.ForeignKey("legal_matters.id", ondelete="SET NULL", name="fk_partners_legal_matter"),
                      nullable=True),
            sa.Column("campaign_id", sa.Integer,
                      sa.ForeignKey("marketing_campaigns.id", ondelete="SET NULL", name="fk_partners_campaign"),
                      nullable=True),
            sa.Column("activated_by", sa.Integer, _user_fk("partners", "activated_by"), nullable=True),
            sa.Column("activated_at", sa.DateTime, nullable=True),
            sa.Column("ended_reason", sa.String(500), nullable=True),
            sa.Column("stage_changed_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column("created_by", sa.Integer, _user_fk("partners", "created_by"), nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_partners_owner_id", "partners", ["owner_id"])
        op.create_index("ix_partners_campaign_id", "partners", ["campaign_id"])
        op.create_index("ix_partners_stage_follow_up", "partners", ["stage", "next_follow_up"])
    if "partner_events" not in tables:
        op.create_table(
            "partner_events",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("partner_id", sa.Integer,
                      sa.ForeignKey("partners.id", ondelete="CASCADE", name="fk_partner_events_partner"),
                      nullable=False),
            sa.Column("at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column("user_id", sa.Integer, _user_fk("partner_events", "user"), nullable=True),
            sa.Column("action", sa.String(20), nullable=False),
            sa.Column("note", sa.Text, nullable=True),
        )
        op.create_index("ix_partner_events_partner_id", "partner_events", ["partner_id"])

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
    if "partnerships_manager" in present_roles:
        bind.execute(sa.text("UPDATE rbac_roles SET description = :d WHERE name = 'partnerships_manager'"),
                     {"d": PARTNERSHIPS_MANAGER})


def downgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "rbac_role_permissions" in tables:
        bind.execute(sa.text("DELETE FROM rbac_role_permissions WHERE permission IN ('partners:read', 'partners:manage')"))
    if "rbac_roles" in tables:
        bind.execute(sa.text("UPDATE rbac_roles SET description = :d WHERE name = 'partnerships_manager'"),
                     {"d": PREVIOUS_DESCRIPTION})
    for table in ("partner_events", "partners"):
        if table in tables:
            op.drop_table(table)
