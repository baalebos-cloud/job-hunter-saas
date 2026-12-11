"""AI Evaluation & QA department, and complimentary plans.

Idempotent. Creates qa_guideline_acks, qa_test_cases, qa_findings, qa_runs, qa_run_checks,
qa_finding_files, qa_finding_events and complimentary_plans.

On databases whose policy matrix is already seeded it adds the qa_analyst role
(qa:read, qa:manage) and grants super_admin qa:read, qa:manage and qa:triage.
"""
import sqlalchemy as sa
from alembic import op

revision = "20261228_qa_department"
down_revision = "20261227_contract_hub"
branch_labels = None
depends_on = None

ROLES = {
    "qa_analyst": ("AI Evaluation & QA: tests the product and checks the quality of AI output (test data only)",
                   ("qa:read", "qa:manage")),
}
GRANTS = {"super_admin": ("qa:read", "qa:manage", "qa:triage")}
TABLES = ("qa_finding_events", "qa_finding_files", "qa_run_checks", "qa_runs", "qa_findings", "qa_test_cases", "qa_guideline_acks",
          "complimentary_plans")


def _user_fk(table, column):
    return sa.ForeignKey("users.id", ondelete="SET NULL", name=f"fk_{table}_{column}")


def upgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "qa_guideline_acks" not in tables:
        op.create_table(
            "qa_guideline_acks",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE",
                                                           name="fk_qa_guideline_acks_user"), nullable=False),
            sa.Column("version", sa.Integer, nullable=False),
            sa.Column("acknowledged_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("user_id", "version", name="uq_qa_guideline_acks_user_version"),
        )
    if "qa_test_cases" not in tables:
        op.create_table(
            "qa_test_cases",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("title", sa.String(160), nullable=False),
            sa.Column("area", sa.String(20), nullable=False),
            sa.Column("category", sa.String(20), nullable=False, server_default="functional"),
            sa.Column("regression", sa.Boolean, nullable=False, server_default=sa.false()),
            sa.Column("steps", sa.Text, nullable=False),
            sa.Column("input_resume", sa.Text, nullable=True),
            sa.Column("input_job", sa.Text, nullable=True),
            sa.Column("expected", sa.Text, nullable=False),
            sa.Column("pass_rule", sa.String(1000), nullable=False),
            sa.Column("status", sa.String(10), nullable=False, server_default="active"),
            sa.Column("created_by", sa.Integer, _user_fk("qa_test_cases", "created_by"), nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        )
    if "qa_findings" not in tables:
        op.create_table(
            "qa_findings",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("kind", sa.String(12), nullable=False),
            sa.Column("title", sa.String(160), nullable=False),
            sa.Column("area", sa.String(20), nullable=False),
            sa.Column("severity", sa.String(2), nullable=False),
            sa.Column("rubric", sa.String(24), nullable=True),
            sa.Column("status", sa.String(10), nullable=False, server_default="new"),
            sa.Column("steps", sa.Text, nullable=False),
            sa.Column("expected", sa.Text, nullable=False),
            sa.Column("actual", sa.Text, nullable=False),
            sa.Column("case_id", sa.Integer, sa.ForeignKey("qa_test_cases.id", ondelete="SET NULL",
                                                           name="fk_qa_findings_case"), nullable=True),
            sa.Column("reported_by", sa.Integer, _user_fk("qa_findings", "reported_by"), nullable=True),
            sa.Column("triaged_by", sa.Integer, _user_fk("qa_findings", "triaged_by"), nullable=True),
            sa.Column("decision_note", sa.String(1000), nullable=True),
            sa.Column("status_changed_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_qa_findings_case_id", "qa_findings", ["case_id"])
        op.create_index("ix_qa_findings_created_at", "qa_findings", ["created_at"])
        op.create_index("ix_qa_findings_status_severity", "qa_findings", ["status", "severity"])
    if "qa_runs" not in tables:
        op.create_table(
            "qa_runs",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("case_id", sa.Integer, sa.ForeignKey("qa_test_cases.id", ondelete="CASCADE",
                                                           name="fk_qa_runs_case"), nullable=False),
            sa.Column("result", sa.String(8), nullable=False),
            sa.Column("note", sa.String(2000), nullable=True),
            sa.Column("score", sa.Integer, nullable=True),
            sa.Column("response_seconds", sa.Float, nullable=True),
            sa.Column("build", sa.String(60), nullable=True),
            sa.Column("is_regression", sa.Boolean, nullable=False, server_default=sa.false()),
            sa.Column("finding_id", sa.Integer, sa.ForeignKey("qa_findings.id", ondelete="SET NULL",
                                                              name="fk_qa_runs_finding"), nullable=True),
            sa.Column("run_by", sa.Integer, _user_fk("qa_runs", "run_by"), nullable=True),
            sa.Column("run_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_qa_runs_case_id", "qa_runs", ["case_id"])
        op.create_index("ix_qa_runs_run_at", "qa_runs", ["run_at"])
    if "qa_run_checks" not in tables:
        op.create_table(
            "qa_run_checks",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("run_id", sa.Integer, sa.ForeignKey("qa_runs.id", ondelete="CASCADE",
                                                          name="fk_qa_run_checks_run"), nullable=False),
            sa.Column("check", sa.String(24), nullable=False),
            sa.Column("passed", sa.Boolean, nullable=False),
            sa.UniqueConstraint("run_id", "check", name="uq_qa_run_checks_run_check"),
        )
        op.create_index("ix_qa_run_checks_run_id", "qa_run_checks", ["run_id"])
    if "qa_finding_files" not in tables:
        op.create_table(
            "qa_finding_files",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("finding_id", sa.Integer, sa.ForeignKey("qa_findings.id", ondelete="CASCADE",
                                                              name="fk_qa_finding_files_finding"), nullable=False),
            sa.Column("filename", sa.String(200), nullable=False),
            sa.Column("content_type", sa.String(40), nullable=False),
            sa.Column("size_bytes", sa.Integer, nullable=False),
            sa.Column("sha256", sa.String(64), nullable=False),
            sa.Column("storage_key", sa.String(300), nullable=True),
            sa.Column("content", sa.LargeBinary, nullable=True),
            sa.Column("uploaded_by", sa.Integer, _user_fk("qa_finding_files", "uploaded_by"), nullable=True),
            sa.Column("uploaded_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_qa_finding_files_finding_id", "qa_finding_files", ["finding_id"])
    if "qa_finding_events" not in tables:
        op.create_table(
            "qa_finding_events",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("finding_id", sa.Integer, sa.ForeignKey("qa_findings.id", ondelete="CASCADE",
                                                              name="fk_qa_finding_events_finding"), nullable=False),
            sa.Column("at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column("user_id", sa.Integer, _user_fk("qa_finding_events", "user"), nullable=True),
            sa.Column("action", sa.String(20), nullable=False),
            sa.Column("from_status", sa.String(10), nullable=True),
            sa.Column("to_status", sa.String(10), nullable=True),
            sa.Column("note", sa.String(1000), nullable=True),
        )
        op.create_index("ix_qa_finding_events_finding_id", "qa_finding_events", ["finding_id"])
    if "complimentary_plans" not in tables:
        op.create_table(
            "complimentary_plans",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE",
                                                           name="fk_complimentary_plans_user"), nullable=False),
            sa.Column("plan", sa.String(12), nullable=False),
            sa.Column("reason", sa.String(300), nullable=False),
            sa.Column("starts_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
            sa.Column("expires_at", sa.DateTime, nullable=False),
            sa.Column("granted_by", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL",
                                                              name="fk_complimentary_plans_granted_by"), nullable=True),
            sa.Column("revoked_at", sa.DateTime, nullable=True),
            sa.Column("revoked_by", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL",
                                                              name="fk_complimentary_plans_revoked_by"), nullable=True),
        )
        op.create_index("ix_complimentary_plans_user_active", "complimentary_plans",
                        ["user_id", "revoked_at", "expires_at"])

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
    if "rbac_role_permissions" in tables:
        bind.execute(sa.text("DELETE FROM rbac_role_permissions WHERE role = 'qa_analyst' OR permission IN "
                             "('qa:read', 'qa:manage', 'qa:triage')"))
    if "rbac_roles" in tables:
        bind.execute(sa.text("DELETE FROM rbac_roles WHERE name = 'qa_analyst'"))
    for table in TABLES:
        if table in tables:
            op.drop_table(table)
