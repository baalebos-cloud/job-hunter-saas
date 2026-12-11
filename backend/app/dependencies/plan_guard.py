# =============================================================================
# backend/app/dependencies/plan_guard.py
# Usage tracking + plan enforcement middleware
# Drop-in Depends() for any route that should be gated by plan limits
# =============================================================================
from datetime import datetime
from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import get_current_user
from backend.app.models.user import User
from backend.app.models.subscription import Subscription, PLANS


def is_plan_exempt(user) -> bool:
    """Verified administrators and the platform owner are never limited by plan quotas.

    Admin is the ``users.is_admin`` flag (set for the owner by
    ``scripts/provision_owner.py``) or the RBAC owner role ``super_admin``.
    """
    return bool(user and getattr(user, "is_verified", False)
                and (getattr(user, "is_admin", False) or getattr(user, "role", None) == "super_admin"))


OWNER_PLAN = "enterprise"


def effective_plan(user, stored_plan: str | None, status: str | None = "active") -> str:
    """The plan a user actually has. The platform owner and verified admins hold
    Enterprise for life: derived from their role, so it never expires, needs no
    payment record, and no billing event can downgrade it."""
    if is_plan_exempt(user):
        return OWNER_PLAN
    return stored_plan if stored_plan and status == "active" else "free"


def paid_plan(db: Session, user) -> str:
    """The plan this account pays for (its subscription), or the owner role's plan."""
    sub = db.query(Subscription).filter(Subscription.user_id == user.id).first()
    return effective_plan(user, sub.plan if sub else None, sub.status if sub else None)


def own_plan(db: Session, user) -> str:
    """The plan this account holds by itself: what it pays for, or a higher
    complimentary plan while one is active. A grant never changes the subscription."""
    from backend.app.services.complimentary import active_grant, better
    paid = paid_plan(db, user)
    return paid if paid == OWNER_PLAN else better(paid, active_grant(db, user.id))


def team_owner(db: Session, user):
    """The Enterprise owner whose team this user belongs to, or None.

    Live check: when the owner's Enterprise plan ends, members fall back to
    their own plan straight away; when it is renewed, they get it back."""
    from backend.app.models.team import TeamMember
    row = db.query(TeamMember).filter(TeamMember.user_id == user.id, TeamMember.status == "active").first()
    if not row:
        return None
    owner = db.get(User, row.owner_id)
    # Only a paid (or lifetime) Enterprise plan carries a team; a complimentary one does not.
    return owner if owner and paid_plan(db, owner) == "enterprise" else None


def plan_for(db: Session, user) -> str:
    """The plan a user can use right now: their own, or Enterprise through a team."""
    plan = own_plan(db, user)
    if plan != "enterprise" and team_owner(db, user) is not None:
        return "enterprise"
    return plan


def _unlimited(db: Session, user) -> bool:
    """Owner/admins, and members of an Enterprise team, are never limited by quotas."""
    return is_plan_exempt(user) or (user is not None and team_owner(db, user) is not None)


def _get_or_create_sub(user_id: int, db: Session) -> Subscription:
    sub = db.query(Subscription).filter(Subscription.user_id == user_id).first()
    if not sub:
        sub = Subscription(user_id=user_id, plan="free")
        db.add(sub)
        db.commit()
        db.refresh(sub)
    return sub


def shared_free_scans(db: Session, user) -> int:
    """Free scans already used this month by other free accounts created from the
    same network or device. A second account does not bring a second free allowance;
    paid accounts and trusted (allow-listed) networks are never counted."""
    if user is None:
        return 0
    from backend.app.services.account_integrity import linked_accounts
    now = datetime.utcnow()
    used = 0
    for other in linked_accounts(db, user):
        if _unlimited(db, other) or own_plan(db, other) != "free":
            continue
        sub = db.query(Subscription).filter(Subscription.user_id == other.id).first()
        if sub and sub.reset_date and (sub.reset_date.year, sub.reset_date.month) == (now.year, now.month):
            used += sub.scans_this_month or 0
    return used


def _free_limit_reached(db: Session, user, sub, limit: int) -> tuple[bool, int]:
    used = (sub.scans_this_month or 0) + (shared_free_scans(db, user) if limit != -1 and own_plan(db, user) == "free" else 0)
    return limit != -1 and used >= limit, used


def require_scan_quota(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> User:
    """
    Enforce monthly scan limits based on plan.
    - Free:       3 scans/month
    - Pro/Enterprise: unlimited
    - Verified admins / the owner: unlimited (``is_plan_exempt``)
    Raises 403 with upgrade message when limit is reached.
    Usage:
        @router.post("/upload")
        async def upload_resume(..., _=Depends(require_scan_quota)):
    """
    if _unlimited(db, current_user):
        return current_user
    sub = _get_or_create_sub(current_user.id, db)
    plan_info = PLANS.get(own_plan(db, current_user), PLANS["free"])

    # Reset count at the start of a new month
    now = datetime.utcnow()
    if sub.reset_date.month != now.month or sub.reset_date.year != now.year:
        sub.scans_this_month = 0
        sub.reset_date = now
        db.commit()

    limit = plan_info["scans_per_month"]

    # -1 means unlimited (Pro/Enterprise). Free scans are shared with other free
    # accounts created from the same network or device.
    reached, used = _free_limit_reached(db, current_user, sub, limit)
    if reached:
        shared = used > (sub.scans_this_month or 0)
        raise HTTPException(
            status_code=403,
            detail={
                "error":        "scan_limit_reached",
                "message":      (f"The {limit} free scans for this month have been used on this network or device."
                                 if shared else f"You've used all {limit} free scan{'s' if limit != 1 else ''} this month."),
                "scans_used":   used,
                "scans_limit":  limit,
                "plan":         sub.plan,
                "upgrade_url":  "/pricing",
            }
        )

    # Usage is charged only when a complete resume is saved.

    return current_user


def require_pro(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> User:
    """
    Block free users from Pro-only features (bulk export, API access, team features).
    Usage:
        @router.get("/export/all")
        def export_all(..., _=Depends(require_pro)):
    """
    if plan_for(db, current_user) in ("pro", "enterprise"):
        return current_user
    sub = _get_or_create_sub(current_user.id, db)
    raise HTTPException(
        status_code=403,
        detail={
            "error":       "pro_required",
            "message":     "This feature requires a Pro or Enterprise plan.",
            "plan":        sub.plan,
            "upgrade_url": "/pricing",
        }
    )


def consume_scan(user_id, db):
    if _unlimited(db, db.get(User, user_id)):
        return  # unlimited: nothing to count against a quota
    sub = db.query(Subscription).filter(Subscription.user_id == user_id).with_for_update().first()
    if not sub: raise HTTPException(409, "Subscription not initialized")
    limit = PLANS.get(own_plan(db, db.get(User, user_id)), PLANS['free'])['scans_per_month']
    if _free_limit_reached(db, db.get(User, user_id), sub, limit)[0]:
        raise HTTPException(403, "Monthly scan limit reached")
    sub.scans_this_month += 1


def remaining_scans(user_id, db):
    """Scans left this month, or None for unlimited plans and exempt users."""
    if _unlimited(db, db.get(User, user_id)):
        return None
    sub = db.query(Subscription).filter(Subscription.user_id == user_id).first()
    if not sub:
        return None
    limit = PLANS.get(own_plan(db, db.get(User, user_id)), PLANS['free'])['scans_per_month']
    return None if limit == -1 else max(limit - _free_limit_reached(db, db.get(User, user_id), sub, limit)[1], 0)
