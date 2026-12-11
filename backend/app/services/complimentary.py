"""Complimentary plans: the owner gives one account Pro or Enterprise for a set time.

The grant sits beside the account's subscription and never changes it, so a
paying customer keeps what they pay for, and the grant simply stops counting on
its end date. Grants are never counted as paid subscriptions or revenue.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from backend.app.models.complimentary import ComplimentaryPlan

PLANS = ('pro', 'enterprise')
RANK = {'free': 0, 'pro': 1, 'enterprise': 2}
MAX_DAYS = 365


def active_grant(db: Session, user_id: int, now: datetime | None = None) -> ComplimentaryPlan | None:
    now = now or datetime.utcnow()
    return (db.query(ComplimentaryPlan)
            .filter(ComplimentaryPlan.user_id == user_id, ComplimentaryPlan.revoked_at.is_(None),
                    ComplimentaryPlan.starts_at <= now, ComplimentaryPlan.expires_at > now)
            .order_by(ComplimentaryPlan.expires_at.desc()).first())


def active_grants(db: Session, user_ids, now: datetime | None = None) -> dict[int, ComplimentaryPlan]:
    ids = list({i for i in user_ids if i})
    if not ids:
        return {}
    now = now or datetime.utcnow()
    rows = (db.query(ComplimentaryPlan)
            .filter(ComplimentaryPlan.user_id.in_(ids), ComplimentaryPlan.revoked_at.is_(None),
                    ComplimentaryPlan.starts_at <= now, ComplimentaryPlan.expires_at > now)
            .order_by(ComplimentaryPlan.expires_at).all())
    return {row.user_id: row for row in rows}     # the latest-ending grant wins


def better(paid: str, grant: ComplimentaryPlan | None) -> str:
    """The higher of the paid plan and the complimentary one."""
    if grant and RANK.get(grant.plan, 0) > RANK.get(paid, 0):
        return grant.plan
    return paid


def grant(db: Session, admin, target, plan: str, days: int, reason: str) -> ComplimentaryPlan:
    from backend.app.dependencies.plan_guard import is_plan_exempt
    if plan not in PLANS:
        raise ValueError('Choose Pro or Enterprise.')
    if not isinstance(days, int) or not 1 <= days <= MAX_DAYS:
        raise ValueError(f'Choose a period between 1 and {MAX_DAYS} days.')
    reason = (reason or '').strip()
    if len(reason) < 3:
        raise ValueError('Give a reason for the complimentary plan.')
    if is_plan_exempt(target):
        raise ValueError('This account already has Enterprise for life.')
    now = datetime.utcnow()
    current = active_grant(db, target.id, now)
    if current:                                   # a new grant replaces the current one
        current.revoked_at, current.revoked_by = now, admin.id
    row = ComplimentaryPlan(user_id=target.id, plan=plan, reason=reason[:300], starts_at=now,
                            expires_at=now + timedelta(days=days), granted_by=admin.id)
    db.add(row)
    db.commit()
    return row


def revoke(db: Session, admin, target) -> ComplimentaryPlan:
    row = active_grant(db, target.id)
    if not row:
        raise LookupError('This account has no complimentary plan.')
    row.revoked_at, row.revoked_by = datetime.utcnow(), admin.id
    db.commit()
    return row


def view(row: ComplimentaryPlan | None) -> dict | None:
    if not row:
        return None
    return {'plan': row.plan, 'reason': row.reason, 'starts_at': row.starts_at.isoformat(),
            'expires_at': row.expires_at.isoformat()}
