"""Departments for Baalebos staff (people with a staff role in the Owner console).

Each staff member belongs to one department. It is set when they are invited
(or changed later in Access control); without one, the role's usual department
applies. Departments group people only: they never grant access, which still
comes from the role's permissions.

"My team" lets staff see who else works in their department: name, role and
whether they have joined. It shows no email address, phone, sign-in activity or
anyone outside the department, and there is no messaging: it is a directory,
not a contact channel. Admins (users:manage_roles) see every department.
"""
from __future__ import annotations

from backend.app.models.user import User

DEPARTMENTS = {
    'leadership': ('Leadership', 'Founders and managers: decisions, approvals and escalations'),
    'engineering': ('Engineering', 'Builds and runs the platform'),
    'product': ('Product', 'Roadmap, features and user feedback'),
    'support': ('Customer Support', 'Answers customer requests'),
    'marketing': ('Marketing', 'Brand, campaigns, community, ambassadors, partnerships and growth'),
    'sales': ('Sales & Partnerships', 'Employers, partners and enterprise customers'),
    'finance': ('Finance', 'Revenue, subscriptions, payments and reporting'),
    'people': ('People (HR)', 'Hiring, onboarding and staff matters'),
    'legal': ('Legal & Compliance', 'Policies, contracts and data protection'),
    'operations': ('Operations', 'Day-to-day running of the business'),
    'security': ('Security', 'Security review and the audit trail'),
    'quality': ('AI Evaluation & QA', 'Tests the product and checks the quality of AI output'),
}

# The department a role usually sits in, used when none was chosen.
ROLE_DEPARTMENT = {
    'super_admin': 'leadership',
    'product_manager': 'product',
    'social_media_manager': 'marketing',
    'head_of_marketing': 'marketing',
    'marketing_manager': 'marketing',
    'community_manager': 'marketing',
    'ambassador_lead': 'marketing',
    'partnerships_manager': 'marketing',
    'growth_analyst': 'marketing',
    'general_counsel': 'legal',
    'legal_counsel': 'legal',
    'privacy_officer': 'legal',
    'legal_viewer': 'legal',
    'compliance_officer': 'legal',
    'security_auditor': 'security',
    'engineering_lead': 'engineering',
    'finance_manager': 'finance',
    'finance_analyst': 'finance',
    'viewer': 'operations',
    'qa_analyst': 'quality',
}

ROLE_LABELS = {
    'super_admin': 'Admin', 'product_manager': 'Product manager', 'social_media_manager': 'Social media manager',
    'general_counsel': 'General Counsel', 'legal_counsel': 'Legal counsel',
    'privacy_officer': 'Privacy & Data Protection Officer', 'legal_viewer': 'Legal viewer',
    'compliance_officer': 'Compliance officer', 'security_auditor': 'Security auditor',
    'engineering_lead': 'Engineering lead', 'finance_manager': 'Finance manager', 'finance_analyst': 'Finance analyst',
    'viewer': 'Viewer', 'head_of_marketing': 'Head of Marketing', 'marketing_manager': 'Marketing manager',
    'community_manager': 'Community manager', 'ambassador_lead': 'Ambassador programme lead',
    'partnerships_manager': 'Partnerships manager', 'growth_analyst': 'Growth analyst',
    'qa_analyst': 'AI evaluation & QA analyst',
}


def valid(key: str | None) -> bool:
    return key in DEPARTMENTS


def department_of(user) -> str | None:
    """The person's department: the one chosen for them, else their role's usual one."""
    if not getattr(user, 'role', None):
        return None
    chosen = getattr(user, 'staff_department', None)
    return chosen if valid(chosen) else ROLE_DEPARTMENT.get(user.role)


def describe(key: str | None) -> dict | None:
    if not valid(key):
        return None
    label, summary = DEPARTMENTS[key]
    return {'key': key, 'label': label, 'summary': summary}


def catalogue() -> list[dict]:
    return [describe(key) for key in DEPARTMENTS]


def _initials(name: str | None, email: str) -> str:
    parts = [p for p in (name or '').split() if p]
    if parts:
        return (parts[0][0] + (parts[-1][0] if len(parts) > 1 else '')).upper()
    return (email[:1] or '?').upper()


def _member(user, me_id: int) -> dict:
    return {'id': user.id, 'name': user.full_name or 'Team member', 'initials': _initials(user.full_name, user.email),
            'role': user.role, 'role_label': ROLE_LABELS.get(user.role, user.role), 'is_you': user.id == me_id}


def team_view(db, me, *, see_all: bool) -> dict:
    """Staff directory. Without ``see_all`` only the viewer's own department is returned."""
    staff = (db.query(User).filter(User.role.isnot(None), User.is_verified.is_(True), User.suspended_at.is_(None))
             .order_by(User.full_name, User.id).all())
    mine = department_of(me)
    groups: dict[str, list] = {}
    for user in staff:
        key = department_of(user)
        if key and (see_all or key == mine):
            groups.setdefault(key, []).append(_member(user, me.id))
    departments = [{**describe(key), 'members': groups[key], 'is_mine': key == mine}
                   for key in DEPARTMENTS if key in groups]
    return {'my_department': describe(mine), 'departments': departments, 'all_departments': see_all,
            'note': 'A directory of who is in each department. Contact details and activity are not shown.'}
