"""Legal department: document review workflow, change notices and legal roles.

Idempotent. Adds the review, scheduling and notice columns to
legal_document_versions, creates legal_notice_dismissals, and keeps only the
newest published version of each document live (older ones become archived).

On databases whose policy matrix is already seeded it adds the general_counsel,
privacy_officer and legal_viewer roles and the legal:read / approve / publish /
publish_privacy permissions. legal_counsel keeps editing but can no longer publish
(publishing now needs legal:publish). compliance_officer gains read-only access to
the Legal console and no longer runs data export or erasure (privacy:manage).
"""
import sqlalchemy as sa
from alembic import op

revision = "20261218_legal_workflow"
down_revision = "20261217_ats_ai_interviews"
branch_labels = None
depends_on = None

NEW_PERMISSIONS = ("legal:read", "legal:approve", "legal:publish", "legal:publish_privacy")
ROLES = {
    "general_counsel": ("Head of Legal: approves and publishes legal documents",
                        ["legal:read", "legal:manage", "legal:approve", "legal:publish", "privacy:manage",
                         "audit:read", "users:read"]),
    "privacy_officer": ("Privacy & Data Protection: data-subject requests and privacy documents",
                        ["legal:read", "legal:manage", "legal:publish_privacy", "privacy:manage", "audit:read",
                         "users:read"]),
    "legal_viewer": ("Legal documents and their history, read only (auditors, outside counsel)", ["legal:read"]),
}


def _user_column(name):
    return sa.Column(name, sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL", name=f"fk_legal_versions_{name}"),
                     nullable=True)


COLUMNS = [
    ("submitted_by", lambda: _user_column("submitted_by")),
    ("submitted_at", lambda: sa.Column("submitted_at", sa.DateTime, nullable=True)),
    ("approved_by", lambda: _user_column("approved_by")),
    ("approved_at", lambda: sa.Column("approved_at", sa.DateTime, nullable=True)),
    ("review_note", lambda: sa.Column("review_note", sa.String(500), nullable=True)),
    ("published_by", lambda: _user_column("published_by")),
    ("scheduled_for", lambda: sa.Column("scheduled_for", sa.DateTime, nullable=True)),
    ("effective_at", lambda: sa.Column("effective_at", sa.DateTime, nullable=True)),
    ("material", lambda: sa.Column("material", sa.Boolean, nullable=False, server_default=sa.text("false"))),
    ("notice_sent_through", lambda: sa.Column("notice_sent_through", sa.Integer, nullable=False, server_default="0")),
    ("notice_done_at", lambda: sa.Column("notice_done_at", sa.DateTime, nullable=True)),
]


def _columns(bind, table):
    return {c["name"] for c in sa.inspect(bind).get_columns(table)}


def upgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "legal_document_versions" in tables:
        present = _columns(bind, "legal_document_versions")
        missing = [(name, make) for name, make in COLUMNS if name not in present]
        if missing:
            with op.batch_alter_table("legal_document_versions") as batch:
                for name, make in missing:
                    batch.add_column(make())
        # Only the newest published version of each document stays live.
        bind.execute(sa.text(
            "UPDATE legal_document_versions SET status = 'archived' WHERE status = 'published' AND version < "
            "(SELECT MAX(v2.version) FROM legal_document_versions v2 "
            " WHERE v2.slug = legal_document_versions.slug AND v2.status = 'published')"))
        # Versions published before notices existed never send one.
        bind.execute(sa.text("UPDATE legal_document_versions SET notice_done_at = published_at "
                             "WHERE status IN ('published', 'archived') AND notice_done_at IS NULL"))
    if "legal_notice_dismissals" not in tables:
        op.create_table(
            "legal_notice_dismissals",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("version_id", sa.Integer, sa.ForeignKey("legal_document_versions.id", ondelete="CASCADE"),
                      nullable=False),
            sa.Column("dismissed_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("user_id", "version_id", name="uq_legal_notice_dismissal"),
        )
        op.create_index("ix_legal_notice_dismissals_user_id", "legal_notice_dismissals", ["user_id"])

    if not {"rbac_roles", "rbac_role_permissions"} <= tables:
        return
    present_roles = {r[0] for r in bind.execute(sa.text("SELECT name FROM rbac_roles"))}
    if not present_roles:
        return          # matrix seeded from code (which includes these roles) on first use
    present = {(r[0], r[1]) for r in bind.execute(sa.text("SELECT role, permission FROM rbac_role_permissions"))}
    roles = sa.table("rbac_roles", sa.column("name"), sa.column("description"), sa.column("is_system"))
    perms = sa.table("rbac_role_permissions", sa.column("role"), sa.column("permission"))

    def grant(role, permission):
        if role in present_roles and (role, permission) not in present:
            bind.execute(perms.insert().values(role=role, permission=permission))
            present.add((role, permission))

    for name, (description, permissions) in ROLES.items():
        if name not in present_roles:
            bind.execute(roles.insert().values(name=name, description=description, is_system=True))
            present_roles.add(name)
        for permission in permissions:
            grant(name, permission)
    for permission in NEW_PERMISSIONS:
        grant("super_admin", permission)
    grant("legal_counsel", "legal:read")
    grant("compliance_officer", "legal:read")
    bind.execute(sa.text("DELETE FROM rbac_role_permissions WHERE role = 'compliance_officer' "
                         "AND permission = 'privacy:manage'"))
    bind.execute(sa.text("UPDATE rbac_roles SET description = :d WHERE name = 'legal_counsel'"),
                 {"d": "Legal: drafts policies for approval, data-protection requests and the audit trail"})
    bind.execute(sa.text("UPDATE rbac_roles SET description = :d WHERE name = 'compliance_officer'"),
                 {"d": "Compliance: audit evidence, regulatory tracking and legal documents (read only)"})


def downgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if {"rbac_roles", "rbac_role_permissions"} <= tables:
        present_roles = {r[0] for r in bind.execute(sa.text("SELECT name FROM rbac_roles"))}
        bind.execute(sa.text("DELETE FROM rbac_role_permissions WHERE role IN "
                             "('general_counsel', 'privacy_officer', 'legal_viewer') OR permission IN "
                             "('legal:read', 'legal:approve', 'legal:publish', 'legal:publish_privacy')"))
        bind.execute(sa.text("DELETE FROM rbac_roles WHERE name IN "
                             "('general_counsel', 'privacy_officer', 'legal_viewer')"))
        if "compliance_officer" in present_roles:
            exists = bind.execute(sa.text("SELECT 1 FROM rbac_role_permissions WHERE role = 'compliance_officer' "
                                          "AND permission = 'privacy:manage'")).first()
            if not exists:
                bind.execute(sa.text("INSERT INTO rbac_role_permissions (role, permission) "
                                     "VALUES ('compliance_officer', 'privacy:manage')"))
    if "legal_notice_dismissals" in tables:
        op.drop_table("legal_notice_dismissals")
    if "legal_document_versions" in tables:
        # Working copies outside the old two states go back to drafts; archived versions stay readable.
        bind.execute(sa.text("UPDATE legal_document_versions SET status = 'draft' "
                             "WHERE status IN ('in_review', 'approved')"))
        bind.execute(sa.text("UPDATE legal_document_versions SET status = 'published' WHERE status = 'archived'"))
        present = _columns(bind, "legal_document_versions")
        with op.batch_alter_table("legal_document_versions") as batch:
            for name, _ in reversed(COLUMNS):
                if name in present:
                    batch.drop_column(name)
