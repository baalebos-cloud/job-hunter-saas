"""Finance tab figures for the Owner / Team console.

Counts come from the platform's own subscription records and the plan-change
counters written by the Stripe webhook. Monthly revenue is an estimate at list
price and is labelled as one: Stripe stays the source of truth for money
actually collected, refunds, tax and fees. Account details (name, email) are
returned only to roles with ``finance:customers``.
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.models.growth import GrowthCounter
from backend.app.models.subscription import PLANS, Subscription
from backend.app.models.user import User

PAID = ('pro', 'enterprise')
STRIPE_DASHBOARD = 'https://dashboard.stripe.com'
MRR_NOTE = ('Estimate: active paid plans x list price ($19 Pro, $49 Enterprise). It excludes discounts, tax, '
            'refunds and fees. Stripe is the source of truth for money collected.')


def _month_start(d: date, back: int) -> date:
    y, m = d.year, d.month - back
    while m <= 0:
        y, m = y - 1, m + 12
    return date(y, m, 1)


def _monthly_counter(db, kind: str, months: list[date]) -> dict:
    out = {}
    for i, start in enumerate(months):
        end = months[i + 1] if i + 1 < len(months) else None
        q = db.query(func.coalesce(func.sum(GrowthCounter.count), 0)).filter(GrowthCounter.kind == kind,
                                                                               GrowthCounter.day >= start)
        if end:
            q = q.filter(GrowthCounter.day < end)
        out[start] = int(q.scalar() or 0)
    return out


def summary(db: Session, *, include_customers: bool, today: date | None = None) -> dict:
    today = today or datetime.utcnow().date()
    by_plan_status = db.query(Subscription.plan, Subscription.status, func.count(Subscription.id)) \
        .filter(Subscription.plan.in_(PAID)).group_by(Subscription.plan, Subscription.status).all()
    counts = {(plan, status): n for plan, status, n in by_plan_status}
    active = {p: counts.get((p, 'active'), 0) for p in PAID}
    past_due = sum(counts.get((p, 'past_due'), 0) for p in PAID)
    cancelled = sum(counts.get((p, 'cancelled'), 0) for p in PAID)
    est_mrr = sum(active[p] * PLANS[p]['price'] for p in PAID)

    months = [_month_start(today, back) for back in range(11, -1, -1)]
    upgrades = _monthly_counter(db, 'plan:upgraded', months)
    cancels = _monthly_counter(db, 'plan:cancelled', months)
    failures = _monthly_counter(db, 'plan:payment_failed', months)
    first = db.query(func.min(GrowthCounter.day)).filter(GrowthCounter.kind.like('plan:%')).scalar()

    result = {
        'currency': 'USD',
        'plans': [{'plan': p, 'name': PLANS[p]['name'], 'price': PLANS[p]['price'], 'active': active[p],
                   'estimated_mrr': active[p] * PLANS[p]['price']} for p in PAID],
        'active_paid': sum(active.values()),
        'estimated_mrr': est_mrr,
        'estimated_arr': est_mrr * 12,
        'mrr_note': MRR_NOTE,
        'past_due': past_due,
        'cancelled': cancelled,
        'monthly': [{'month': m.strftime('%Y-%m'), 'upgrades': upgrades[m], 'cancellations': cancels[m],
                     'payment_failures': failures[m]} for m in months],
        'tracked_since': first.isoformat() if first else None,
        'stripe_url': STRIPE_DASHBOARD,
        'can_see_customers': include_customers,
    }
    if include_customers:
        rows = (db.query(Subscription, User).join(User, User.id == Subscription.user_id)
                .filter(Subscription.plan.in_(PAID), Subscription.status.in_(('past_due', 'cancelled')))
                .order_by(Subscription.updated_at.desc()).limit(200).all())
        result['attention'] = [{
            'user_id': user.id, 'name': user.full_name, 'email': user.email, 'company': user.company_name,
            'plan': sub.plan, 'status': sub.status,
            'status_label': 'Payment failed' if sub.status == 'past_due' else 'Cancelled',
            'updated_at': sub.updated_at.isoformat() + 'Z' if sub.updated_at else None,
            'has_stripe_customer': bool(sub.stripe_customer_id),
        } for sub, user in rows]
    return result


def csv_rows(data: dict) -> list[list]:
    rows = [['month', 'upgrades', 'cancellations', 'payment_failures']]
    rows += [[m['month'], m['upgrades'], m['cancellations'], m['payment_failures']] for m in data['monthly']]
    rows += [[], ['plan', 'active_subscriptions', 'list_price_usd', 'estimated_mrr_usd']]
    rows += [[p['name'], p['active'], p['price'], p['estimated_mrr']] for p in data['plans']]
    rows += [[], ['note', data['mrr_note']]]
    return rows
