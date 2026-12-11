"""Database-backed RBAC.

Governance roles and their permissions live in ``rbac_roles`` /
``rbac_role_permissions`` (seeded from ``DEFAULT_MATRIX`` by the migration
and on first use). A user's role is ``users.role``. Candidate and employer
access (``require_hr``) is unchanged: it depends on the approved-HR flags,
not on governance roles.
"""
from __future__ import annotations

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import get_current_user

PERMISSIONS = {
    'admin:access': 'Owner console: platform stats, users, jobs, automation',
    'users:read': 'View user accounts and roles',
    'users:manage_roles': 'Assign governance roles and edit the policy matrix',
    'audit:read': 'View the audit trail',
    'audit:export': 'Export audit records and compliance reports',
    'metrics:read': 'View service metrics and alerts',
    'reports:read': 'Download weekly analytical reports',
    'privacy:manage': 'Handle data-subject requests (export / erasure)',
    'system:diagnostics': 'Run provider and infrastructure diagnostics',
    'jobs:manage': 'Moderate job listings and approve employers',
    # Team console (product and marketing staff). None of these expose security
    # tools, user administration or the audit trail.
    'analytics:read': 'Product analytics: totals and trends only, no personal data',
    'growth:read': 'Go-to-market: funnel, plans and estimated revenue, referrals, job alert emails',
    'campaigns:read': 'Campaign results: sign-ups by source and partner link clicks (counts only)',
    'content:read': 'Job insights and ready-to-copy social posts built from live jobs',
    'support:manage': 'Read and answer Help & support requests and Slack requests (contains personal data)',
    'legal:read': 'Open the Legal console and read every legal document, draft and version history (read only)',
    'legal:manage': 'Edit legal documents and submit them for review (cannot publish)',
    'legal:approve': 'Approve legal documents in review, or send them back with notes',
    'legal:publish': 'Publish or schedule any approved legal document',
    'legal:publish_privacy': 'Publish or schedule approved privacy documents only (Privacy, Cookie, AI Use, DPA)',
    'compliance:read': 'Read the compliance register and feature sign-offs',
    'compliance:manage': 'Add and edit compliance register entries (owner, status, review date, evidence)',
    'features:signoff': 'Approve, reject or withdraw the legal sign-off a feature needs before companies can use it',
    'matters:read': 'Read Legal matters (contract reviews, partner agreements, takedowns, disputes) and download their files',
    'matters:manage': 'Open and update Legal matters, add notes and files, close and reopen them',
    'matters:admin': 'Place or lift a legal hold on a matter, and delete closed matters that are not on hold',
    'finance:read': 'Finance: revenue estimate, subscriptions by plan and payment problems (totals only)',
    'finance:customers': 'Finance: the accounts behind failed or cancelled payments (contains personal data)',
    'marketing:read': 'Marketing: campaigns and their results, the content calendar and the feature promotion list',
    'marketing:manage': 'Marketing: plan campaigns, calendar posts and feature wording (cannot approve)',
    'marketing:approve': 'Marketing: approve campaigns, feature wording and community guidelines',
    'community:read': 'Community: communities, member counts, activities, guidelines and their results (no personal data)',
    'community:manage': 'Community: add communities, record member counts, plan activities and draft guidelines',
    'community:contacts': 'Community: the relationship log of moderators and key members (contains personal data)',
    'ambassadors:read': 'Ambassadors: targets, progress, leaderboard and rewards, without names (no personal data)',
    'ambassadors:manage': 'Ambassadors: review applications, record training, set terms and tiers, record rewards (contains personal data)',
    'partners:read': 'Partnerships: the partner pipeline, follow-up dates, Legal review status and results (no contact details)',
    'partners:manage': 'Partnerships: add partners, move them through the pipeline, contact details and notes (contains personal data)',
    'qa:read': 'AI Evaluation & QA: test cases, test runs, findings, the AI quality rubric and the monthly summary (test data only)',
    'qa:manage': 'AI Evaluation & QA: write test cases, log test runs, report findings with screenshots and confirm fixes',
    'qa:triage': 'AI Evaluation & QA: accept or reject findings, set severity, mark them fixed and close them',
}

# Any of these opens the Owner console; each tab still checks its own permission.
CONSOLE_PERMISSIONS = ('admin:access', 'analytics:read', 'growth:read', 'campaigns:read', 'content:read',
                       'support:manage', 'users:manage_roles', 'legal:read', 'legal:manage', 'compliance:read', 'privacy:manage', 'matters:read', 'finance:read',
                       'marketing:read', 'community:read', 'ambassadors:read', 'partners:read', 'qa:read')

DEFAULT_MATRIX = {
    'super_admin': ('Full platform administration', sorted(PERMISSIONS)),
    'security_auditor': ('Read-only security and audit review',
                         ['audit:read', 'audit:export', 'metrics:read', 'reports:read', 'users:read']),
    'engineering_lead': ('Operational health and diagnostics',
                         ['metrics:read', 'reports:read', 'system:diagnostics', 'jobs:manage']),
    'compliance_officer': ('Compliance: audit evidence, the compliance register, feature sign-offs and legal documents (read only)',
                           ['audit:read', 'audit:export', 'reports:read', 'users:read', 'legal:read', 'compliance:read',
                            'compliance:manage', 'features:signoff', 'matters:read']),
    'viewer': ('Read-only dashboards', ['metrics:read', 'reports:read']),
    'product_manager': ('Product, go-to-market and customer support',
                        ['analytics:read', 'growth:read', 'campaigns:read', 'content:read', 'support:manage',
                         'reports:read', 'metrics:read']),
    'social_media_manager': ('Social media: campaigns, the content calendar and content insights (no personal data)',
                             ['analytics:read', 'campaigns:read', 'content:read', 'marketing:read', 'marketing:manage',
                              'community:read']),
    'head_of_marketing': ('Head of Marketing: runs the Marketing department and approves campaigns and feature wording',
                          ['marketing:read', 'marketing:manage', 'marketing:approve', 'analytics:read', 'growth:read',
                           'campaigns:read', 'content:read', 'reports:read', 'community:read', 'community:manage',
                           'community:contacts', 'ambassadors:read', 'ambassadors:manage', 'partners:read',
                           'partners:manage']),
    'marketing_manager': ('Marketing: campaigns, the content calendar and feature promotion (no personal data)',
                          ['marketing:read', 'marketing:manage', 'analytics:read', 'campaigns:read', 'content:read',
                           'community:read', 'ambassadors:read', 'partners:read']),
    'community_manager': ('Marketing: online communities, engagement activities, guidelines and the relationship log',
                          ['marketing:read', 'content:read', 'community:read', 'community:manage', 'community:contacts']),
    'ambassador_lead': ('Marketing: the campus ambassador programme (applications, training, targets and rewards)',
                        ['marketing:read', 'campaigns:read', 'ambassadors:read', 'ambassadors:manage']),
    'partnerships_manager': ('Marketing: the partner pipeline, follow-ups, agreements sent to Legal and joint campaigns',
                             ['marketing:read', 'campaigns:read', 'partners:read', 'partners:manage']),
    'growth_analyst': ('Marketing: registrations, campaign results and growth reports, read only (no personal data)',
                       ['marketing:read', 'analytics:read', 'growth:read', 'campaigns:read', 'reports:read',
                        'community:read', 'ambassadors:read', 'partners:read']),
    'general_counsel': ('Head of Legal: approves and publishes legal documents',
                        ['legal:read', 'legal:manage', 'legal:approve', 'legal:publish', 'privacy:manage',
                         'audit:read', 'users:read', 'compliance:read', 'compliance:manage', 'features:signoff',
                         'matters:read', 'matters:manage', 'matters:admin']),
    'legal_counsel': ('Legal: drafts policies for approval, data-protection requests and the audit trail',
                      ['legal:read', 'legal:manage', 'privacy:manage', 'audit:read', 'users:read', 'compliance:read',
                       'matters:read', 'matters:manage']),
    'privacy_officer': ('Privacy & Data Protection: data-subject requests and privacy documents',
                        ['legal:read', 'legal:manage', 'legal:publish_privacy', 'privacy:manage', 'audit:read',
                         'users:read', 'compliance:read', 'compliance:manage', 'matters:read']),
    'legal_viewer': ('Legal documents and their history, read only (auditors, outside counsel)', ['legal:read', 'compliance:read']),
    'finance_manager': ('Finance: revenue, subscriptions and the accounts behind payment problems',
                        ['finance:read', 'finance:customers', 'reports:read']),
    'finance_analyst': ('Finance: revenue and subscription totals (no personal data)', ['finance:read']),
    'qa_analyst': ('AI Evaluation & QA: tests the product and checks the quality of AI output (test data only)',
                   ['qa:read', 'qa:manage']),
}
ROLES = tuple(DEFAULT_MATRIX)
# super_admin must always be able to administer roles (no lock-out).
LOCKED_PERMISSIONS = {'super_admin': {'admin:access', 'users:manage_roles'}}


def ensure_rbac_seed(db: Session) -> None:
    """Insert the default matrix when the policy tables are empty."""
    from backend.app.models.security import RbacPermission, RbacRole
    if db.query(RbacRole).count():
        return
    for role, (description, permissions) in DEFAULT_MATRIX.items():
        db.add(RbacRole(name=role, description=description, is_system=True))
        db.flush()
        for permission in permissions:
            db.add(RbacPermission(role=role, permission=permission))
    db.commit()


def role_permissions(db: Session, role: str | None) -> set[str]:
    from backend.app.models.security import RbacPermission
    if not role:
        return set()
    ensure_rbac_seed(db)
    return {p for (p,) in db.query(RbacPermission.permission).filter(RbacPermission.role == role).all()}


def policy_matrix(db: Session) -> dict:
    from backend.app.models.security import RbacPermission, RbacRole
    ensure_rbac_seed(db)
    matrix = {r.name: {'description': r.description, 'permissions': []} for r in db.query(RbacRole).order_by(RbacRole.name)}
    for permission in db.query(RbacPermission).order_by(RbacPermission.permission):
        matrix.setdefault(permission.role, {'description': '', 'permissions': []})['permissions'].append(permission.permission)
    return matrix


def has_permission(db: Session, user, permission: str) -> bool:
    return bool(user and user.is_verified and permission in role_permissions(db, user.role))


def require_permission(permission: str):
    if permission not in PERMISSIONS:
        raise ValueError(f'Unknown permission {permission}')

    def dependency(current_user=Depends(get_current_user), db: Session = Depends(get_db)):
        if not has_permission(db, current_user, permission):
            _forbidden(permission)
        return current_user
    dependency.__name__ = f'require_{permission.replace(":", "_")}'
    return dependency


def _forbidden(permission: str):
    try:
        from backend.app.core.metrics import UNAUTHORIZED_ATTEMPTS
        UNAUTHORIZED_ATTEMPTS.labels(status='403', reason=permission).inc()
    except Exception:
        pass
    raise HTTPException(403, 'You do not have permission to perform this action.')


def is_owner(user) -> bool:
    """Platform administrator (super_admin). Kept for existing call sites."""
    return bool(user and user.is_verified and getattr(user, 'role', None) == 'super_admin')


def require_console(permission: str):
    """A team-console permission, with the same two-step verification rule as admins."""
    check = require_permission(permission)

    def dependency(current_user=Depends(check)):
        from backend.app.services.mfa import admin_2fa_required
        if admin_2fa_required() and not current_user.totp_enabled_at:
            raise HTTPException(403, {'code': 'mfa_enrollment_required',
                                      'message': 'Turn on two-step verification to use the console.'})
        return current_user
    dependency.__name__ = f'require_console_{permission.replace(":", "_")}'
    return dependency


_require_admin_access = require_permission('admin:access')


def require_admin(current_user=Depends(_require_admin_access)):
    """Owner console access. With ADMIN_2FA_REQUIRED (default on) the account
    must have two-step verification enabled; sign-in already demanded the code."""
    from backend.app.services.mfa import admin_2fa_required
    if admin_2fa_required() and not current_user.totp_enabled_at:
        raise HTTPException(403, {'code': 'mfa_enrollment_required',
                                  'message': 'Turn on two-step verification to use the Owner console.'})
    return current_user


def require_hr(current_user=Depends(get_current_user)):
    if not is_owner(current_user) and not (current_user.is_hr and current_user.is_verified and current_user.hr_approved):
        raise HTTPException(403, "Approved HR access required.")
    return current_user
