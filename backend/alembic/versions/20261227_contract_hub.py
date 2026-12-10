"""Contract & hourly work hub.

Idempotent. Creates contract_platforms and site_flags. Adds two platforms, micro1
and Mercor, with exactly the wording already live on the Jobs page partner cards
(components/jobs/PartnerBanner.jsx). No other platform is added. The hub stays
hidden from members (no site_flags row means off) until an admin switches it on.
No new permissions: the console panel uses admin:access.
"""
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "20261227_contract_hub"
down_revision = "20261226_marketing_growth"
branch_labels = None
depends_on = None

NOTE = "Carried over unchanged from the partner card already live on the Jobs page."
SEED = [
    {"slug": "micro1", "name": "micro1", "label": "Partner opportunity",
     "headline": "AI training & expert roles at micro1",
     "description": "Work remotely on flexible projects that train frontier AI models for leading AI companies. "
                    "Roles for engineers, data specialists and domain experts; no prior AI-training experience needed.",
     "facts": ["Remote, worldwide", "Paid hourly", "Flexible hours"], "pay_type": "hourly",
     "url": "https://refer.micro1.ai/referral/jobs?referralCode=ff238650-b95b-4a56-b3ae-b0dafef81ed2"
            "&utm_source=referral&utm_medium=share&utm_campaign=job_referral",
     "is_referral": True, "disclaimer": None, "sort_order": 10},
    {"slug": "mercor", "name": "Mercor", "label": "Referral opportunity",
     "headline": "Remote contract & expert projects on Mercor",
     "description": "Mercor connects professionals with remote, project-based work for AI labs and companies. "
                    "Browse open projects and apply on Mercor.",
     "facts": ["Remote", "Paid hourly", "Project-based"], "pay_type": "hourly",
     "url": "https://t.mercor.com/BQOQx",
     "is_referral": True, "disclaimer": "Not affiliated with Mercor.", "sort_order": 20},
]


def upgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())

    if "contract_platforms" not in tables:
        op.create_table(
            "contract_platforms",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("slug", sa.String(40), nullable=False),
            sa.Column("name", sa.String(80), nullable=False),
            sa.Column("label", sa.String(40), nullable=False),
            sa.Column("headline", sa.String(160), nullable=False),
            sa.Column("description", sa.String(1000), nullable=False),
            sa.Column("facts", sa.JSON(), nullable=False),
            sa.Column("pay_type", sa.String(20), nullable=False),
            sa.Column("url", sa.String(500), nullable=False),
            sa.Column("is_referral", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("disclaimer", sa.String(300), nullable=True),
            sa.Column("status", sa.String(10), nullable=False, server_default="draft"),
            sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("verification_note", sa.String(500), nullable=True),
            sa.Column("verified_by_id", sa.Integer(),
                      sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_contract_platform_verifier"), nullable=True),
            sa.Column("verified_at", sa.DateTime(), nullable=True),
            sa.Column("sort_order", sa.Integer(), nullable=False, server_default="100"),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_contract_platforms_slug", "contract_platforms", ["slug"], unique=True)
        op.create_index("ix_contract_platforms_status", "contract_platforms", ["status"])

    if "site_flags" not in tables:
        op.create_table(
            "site_flags",
            sa.Column("key", sa.String(60), primary_key=True),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("updated_by_id", sa.Integer(),
                      sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_site_flag_updater"), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )

    platforms = sa.table(
        "contract_platforms", sa.column("slug"), sa.column("name"), sa.column("label"), sa.column("headline"),
        sa.column("description"), sa.column("facts", sa.JSON()), sa.column("pay_type"), sa.column("url"),
        sa.column("is_referral"), sa.column("disclaimer"), sa.column("status"), sa.column("verified"),
        sa.column("verification_note"), sa.column("verified_at"), sa.column("sort_order"),
        sa.column("created_at"), sa.column("updated_at"))
    present = {r[0] for r in bind.execute(sa.text("SELECT slug FROM contract_platforms"))}
    now = datetime.utcnow()
    for row in SEED:
        if row["slug"] not in present:
            bind.execute(platforms.insert().values(**row, status="live", verified=True, verification_note=NOTE,
                                                   verified_at=now, created_at=now, updated_at=now))


def downgrade():
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "site_flags" in tables:
        op.drop_table("site_flags")
    if "contract_platforms" in tables:
        op.drop_table("contract_platforms")
