"""Marketing M3: campus ambassador programme.

Idempotent. Creates ambassador_applications, ambassadors, ambassador_training_modules,
ambassador_training_completions, ambassador_terms, ambassador_reward_tiers and
ambassador_rewards, and adds referrals.ambassador_id.

On databases whose policy matrix is already seeded it grants:
  super_admin, head_of_marketing, ambassador_lead: ambassadors:read, ambassadors:manage
  marketing_manager, growth_analyst: ambassadors:read
and updates the ambassador_lead role description.

The public application page stays closed until Legal approves the
``ambassador_applications`` feature sign-off; nothing here approves it.
"""
import sqlalchemy as sa
from alembic import op

revision = "20261224_marketing_ambassadors"
down_revision = "20261223_marketing_community"
branch_labels = None
depends_on = None

ALL = ("ambassadors:read", "ambassadors:manage")
GRANTS = {
    "super_admin": ALL,
    "head_of_marketing": ALL,
    "ambassador_lead": ALL,
    "marketing_manager": ("ambassadors:read",),
    "growth_analyst": ("ambassadors:read",),
}
AMBASSADOR_LEAD = "Marketing: the campus ambassador programme (applications, training, targets and rewards)"
TABLES = ("ambassador_rewards", "ambassador_reward_tiers", "ambassador_terms", "ambassador_training_completions",
          "ambassador_training_modules", "ambassadors", "ambassador_applications")


def _user_fk(table, column):
    return sa.ForeignKey("users.id", ondelete="SET NULL", name=f"fk_{table}_{column}")


def upgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "ambassador_applications" not in tables:
        op.create_table(
            "ambassador_applications",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("email", sa.String(254), nullable=False),
            sa.Column("school", sa.String(160), nullable=False),
            sa.Column("country", sa.String(80), nullable=False),
            sa.Column("motivation", sa.Text, nullable=False),
            sa.Column("consent_at", sa.DateTime, nullable=False),
            sa.Column("status", sa.String(10), nullable=False, server_default="new"),
            sa.Column("review_note", sa.String(1000), nullable=True),
            sa.Column("reviewed_by", sa.Integer, _user_fk("ambassador_applications", "reviewed_by"), nullable=True),
            sa.Column("reviewed_at", sa.DateTime, nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_ambassador_applications_email", "ambassador_applications", ["email"])
    if "ambassadors" not in tables:
        op.create_table(
            "ambassadors",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE", name="fk_ambassadors_user"),
                      nullable=False),
            sa.Column("application_id", sa.Integer,
                      sa.ForeignKey("ambassador_applications.id", ondelete="SET NULL", name="fk_ambassadors_application"),
                      nullable=True),
            sa.Column("code", sa.String(24), nullable=False),
            sa.Column("school", sa.String(160), nullable=True),
            sa.Column("country", sa.String(80), nullable=True),
            sa.Column("status", sa.String(10), nullable=False, server_default="active"),
            sa.Column("training_completed_at", sa.DateTime, nullable=True),
            sa.Column("approved_by", sa.Integer, _user_fk("ambassadors", "approved_by"), nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("user_id", name="uq_ambassadors_user_id"),
            sa.UniqueConstraint("code", name="uq_ambassadors_code"),
        )
    if "ambassador_training_modules" not in tables:
        op.create_table(
            "ambassador_training_modules",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("title", sa.String(160), nullable=False),
            sa.Column("description", sa.String(1000), nullable=True),
            sa.Column("url", sa.String(500), nullable=True),
            sa.Column("required", sa.Boolean, nullable=False, server_default=sa.true()),
            sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
            sa.Column("position", sa.Integer, nullable=False, server_default="0"),
            sa.Column("created_by", sa.Integer, _user_fk("ambassador_training_modules", "created_by"), nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        )
    if "ambassador_training_completions" not in tables:
        op.create_table(
            "ambassador_training_completions",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("ambassador_id", sa.Integer,
                      sa.ForeignKey("ambassadors.id", ondelete="CASCADE", name="fk_ambassador_training_completions_amb"),
                      nullable=False),
            sa.Column("module_id", sa.Integer,
                      sa.ForeignKey("ambassador_training_modules.id", ondelete="CASCADE",
                                    name="fk_ambassador_training_completions_module"), nullable=False),
            sa.Column("completed_on", sa.Date, nullable=False),
            sa.Column("recorded_by", sa.Integer, _user_fk("ambassador_training_completions", "recorded_by"),
                      nullable=True),
            sa.Column("recorded_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("ambassador_id", "module_id", name="uq_ambassador_training_completion"),
        )
        op.create_index("ix_ambassador_training_completions_ambassador_id", "ambassador_training_completions",
                        ["ambassador_id"])
    if "ambassador_terms" not in tables:
        op.create_table(
            "ambassador_terms",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("name", sa.String(80), nullable=False),
            sa.Column("starts_on", sa.Date, nullable=False),
            sa.Column("ends_on", sa.Date, nullable=False),
            sa.Column("target_verified", sa.Integer, nullable=False),
            sa.Column("created_by", sa.Integer, _user_fk("ambassador_terms", "created_by"), nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        )
    if "ambassador_reward_tiers" not in tables:
        op.create_table(
            "ambassador_reward_tiers",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("name", sa.String(60), nullable=False),
            sa.Column("min_verified", sa.Integer, nullable=False),
            sa.Column("reward", sa.String(300), nullable=False),
            sa.Column("created_by", sa.Integer, _user_fk("ambassador_reward_tiers", "created_by"), nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        )
    if "ambassador_rewards" not in tables:
        op.create_table(
            "ambassador_rewards",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("ambassador_id", sa.Integer,
                      sa.ForeignKey("ambassadors.id", ondelete="CASCADE", name="fk_ambassador_rewards_amb"),
                      nullable=False),
            sa.Column("term_id", sa.Integer,
                      sa.ForeignKey("ambassador_terms.id", ondelete="SET NULL", name="fk_ambassador_rewards_term"),
                      nullable=True),
            sa.Column("tier_id", sa.Integer,
                      sa.ForeignKey("ambassador_reward_tiers.id", ondelete="SET NULL", name="fk_ambassador_rewards_tier"),
                      nullable=True),
            sa.Column("description", sa.String(300), nullable=False),
            sa.Column("issued_on", sa.Date, nullable=False),
            sa.Column("issued_by", sa.Integer, _user_fk("ambassador_rewards", "issued_by"), nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_ambassador_rewards_term", "ambassador_rewards", ["term_id", "ambassador_id"])
    if "referrals" in tables:
        columns = {c["name"] for c in sa.inspect(bind).get_columns("referrals")}
        if "ambassador_id" not in columns:
            with op.batch_alter_table("referrals") as batch:
                batch.add_column(sa.Column("ambassador_id", sa.Integer, nullable=True))
                batch.create_foreign_key("fk_referrals_ambassador", "ambassadors", ["ambassador_id"], ["id"],
                                         ondelete="SET NULL")
                batch.create_index("ix_referrals_ambassador_id", ["ambassador_id"])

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
    if "ambassador_lead" in present_roles:
        bind.execute(sa.text("UPDATE rbac_roles SET description = :d WHERE name = 'ambassador_lead'"),
                     {"d": AMBASSADOR_LEAD})


def downgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "rbac_role_permissions" in tables:
        bind.execute(sa.text("DELETE FROM rbac_role_permissions WHERE permission IN "
                             "('ambassadors:read', 'ambassadors:manage')"))
    if "referrals" in tables:
        columns = {c["name"] for c in sa.inspect(bind).get_columns("referrals")}
        if "ambassador_id" in columns:
            with op.batch_alter_table("referrals") as batch:
                batch.drop_index("ix_referrals_ambassador_id")
                batch.drop_constraint("fk_referrals_ambassador", type_="foreignkey")
                batch.drop_column("ambassador_id")
    for table in TABLES:
        if table in tables:
            op.drop_table(table)
