"""Marketing M5: growth and performance (Team console > Marketing > Performance).

Every figure is counted from the platform's own records for one calendar month:

* registrations: job-seeker accounts created (daily for the month, weekly for 12
  weeks, monthly for 12 months), with how many verified their email;
* active users: counted once per account per UTC day from the day tracking began
  (growth_counters ``active:jobseeker`` / ``active:employer``). There is no history
  before that day, so earlier days are shown as "not tracked", never estimated.
  "Active in the last 7 / 30 days" comes from each account's last active day;
* sources: clicks, sign-ups, verified and paid accounts for every campaign,
  community, community activity, partner and ambassador, for sign-ups in the month;
* feedback: the 1-5 ratings given in the month, as totals, with comments shown
  without names;
* notes: plain rules over the numbers above. No AI writes or changes any figure.
"""
from __future__ import annotations

import calendar
import csv
import io
from collections import Counter
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.models.ambassador import Ambassador
from backend.app.models.community import Community, CommunityActivity
from backend.app.models.feedback import UserFeedback
from backend.app.models.growth import GrowthCounter
from backend.app.models.marketing import MarketingCampaign
from backend.app.models.partner import Partner
from backend.app.models.referral import Referral
from backend.app.models.subscription import Subscription
from backend.app.models.user import User
from backend.app.services.marketing import CLICK_PREFIX

PAID = ('pro', 'enterprise')
ACTIVE_KINDS = {'jobseeker': 'active:jobseeker', 'employer': 'active:employer'}
FEEDBACK_MAX_COMMENTS = 50


def month_key(day: date) -> str:
    return f'{day.year:04d}-{day.month:02d}'


def parse_month(value: str | None, today: date) -> tuple[date, date]:
    """First and last day of the month 'YYYY-MM' (default: this month). No future months."""
    if not value:
        year, month = today.year, today.month
    else:
        try:
            year, month = (int(x) for x in value.split('-'))
            date(year, month, 1)
        except (ValueError, TypeError):
            raise ValueError('Month must look like 2027-01.')
    start = date(year, month, 1)
    if start > today:
        raise ValueError('That month has not started yet.')
    return start, date(year, month, calendar.monthrange(year, month)[1])


def _bounds(start: date, end: date):
    return datetime.combine(start, datetime.min.time()), datetime.combine(end + timedelta(days=1), datetime.min.time())


def _candidates(db: Session):
    return db.query(User).filter(User.is_hr.isnot(True), User.role.is_(None))


def _pct(part, whole):
    return round(100 * part / whole, 1) if whole else None


def _prev_month(start: date) -> tuple[date, date]:
    last = start - timedelta(days=1)
    return date(last.year, last.month, 1), last


# ── Registrations ────────────────────────────────────────────────────────────

def registrations(db: Session, start: date, end: date, today: date) -> dict:
    lo, hi = _bounds(start, end)
    rows = _candidates(db).with_entities(User.created_at, User.is_verified) \
        .filter(User.created_at >= lo, User.created_at < hi).all()
    per_day = Counter(c.date() for c, _ in rows)
    last = min(end, today)
    daily = [{'date': (start + timedelta(days=i)).isoformat(), 'count': per_day.get(start + timedelta(days=i), 0)}
             for i in range((last - start).days + 1)]
    p_start, p_end = _prev_month(start)
    p_lo, p_hi = _bounds(p_start, p_end)
    previous = _candidates(db).filter(User.created_at >= p_lo, User.created_at < p_hi).count()
    employers = db.query(User).filter(User.is_hr.is_(True), User.created_at >= lo, User.created_at < hi).count()
    # Weekly (Monday-start) for the 12 weeks ending with the month, monthly for 12 months.
    week_end = last - timedelta(days=last.weekday()) + timedelta(days=6)
    week_start = week_end - timedelta(days=83)
    w_lo, w_hi = _bounds(week_start, week_end)
    weeks = Counter()
    for (created,) in _candidates(db).with_entities(User.created_at).filter(User.created_at >= w_lo, User.created_at < w_hi):
        d = created.date()
        weeks[d - timedelta(days=d.weekday())] += 1
    weekly = [{'week_of': (week_start + timedelta(weeks=i)).isoformat(),
               'count': weeks.get(week_start + timedelta(weeks=i), 0)} for i in range(12)]
    months, cursor = [], start
    for _ in range(12):
        months.append(cursor)
        cursor = _prev_month(cursor)[0]
    m_lo = _bounds(months[-1], end)[0]
    per_month = Counter(month_key(c.date()) for (c,) in _candidates(db).with_entities(User.created_at)
                        .filter(User.created_at >= m_lo, User.created_at < hi))
    monthly = [{'month': month_key(m), 'count': per_month.get(month_key(m), 0)} for m in reversed(months)]
    total = len(rows)
    verified = sum(1 for _, v in rows if v)
    return {'total': total, 'verified': verified, 'verified_pct': _pct(verified, total), 'previous_month': previous,
            'change_pct': _pct(total - previous, previous), 'employers': employers,
            'daily': daily, 'weekly': weekly, 'monthly': monthly}


# ── Active users ─────────────────────────────────────────────────────────────

def active(db: Session, start: date, end: date, today: date) -> dict:
    first = {key: db.query(func.min(GrowthCounter.day)).filter(GrowthCounter.kind == kind).scalar()
             for key, kind in ACTIVE_KINDS.items()}
    since = min((d for d in first.values() if d), default=None)
    last = min(end, today)
    counts = {(k, d): n for k, d, n in db.query(GrowthCounter.kind, GrowthCounter.day, GrowthCounter.count)
              .filter(GrowthCounter.kind.in_(list(ACTIVE_KINDS.values())), GrowthCounter.day >= start,
                      GrowthCounter.day <= last)}
    daily = []
    for i in range((last - start).days + 1):
        day = start + timedelta(days=i)
        tracked = since is not None and day >= since
        daily.append({'date': day.isoformat(), 'tracked': tracked,
                      'jobseekers': counts.get((ACTIVE_KINDS['jobseeker'], day), 0) if tracked else None,
                      'employers': counts.get((ACTIVE_KINDS['employer'], day), 0) if tracked else None})
    tracked_days = [d for d in daily if d['tracked']]
    current = end >= today
    recent = {}
    for days in (7, 30):
        if current and since and (today - since).days + 1 >= days:
            recent[f'last_{days}_days'] = _candidates(db).filter(User.last_active_on >= today - timedelta(days=days - 1)).count()
        else:
            recent[f'last_{days}_days'] = None     # not enough tracked days yet, or a past month
    return {
        'tracking_since': since.isoformat() if since else None,
        'daily': daily,
        'average_daily_jobseekers': round(sum(d['jobseekers'] for d in tracked_days) / len(tracked_days), 1)
        if tracked_days else None,
        'peak_daily_jobseekers': max((d['jobseekers'] for d in tracked_days), default=None),
        **recent,
    }


# ── Sources ──────────────────────────────────────────────────────────────────

def _code_results(db: Session, codes: list[str], start: date, end: date, today: date, paid_ids: set) -> dict:
    out = {c: {'clicks': 0, 'signups': 0, 'verified': 0, 'paid': 0} for c in codes}
    if not codes:
        return out
    kinds = {CLICK_PREFIX + c: c for c in codes}
    for kind, total in (db.query(GrowthCounter.kind, func.sum(GrowthCounter.count))
                        .filter(GrowthCounter.kind.in_(list(kinds)), GrowthCounter.day >= start,
                                GrowthCounter.day <= min(end, today)).group_by(GrowthCounter.kind)):
        out[kinds[kind]]['clicks'] = int(total or 0)
    lo, hi = _bounds(start, end)
    for uid, verified, code in (_candidates(db).with_entities(User.id, User.is_verified, func.lower(User.signup_utm_campaign))
                                .filter(func.lower(User.signup_utm_campaign).in_(codes),
                                        User.created_at >= lo, User.created_at < hi)):
        bucket = out[code]
        bucket['signups'] += 1
        bucket['verified'] += 1 if verified else 0
        bucket['paid'] += 1 if uid in paid_ids else 0
    return out


def _row(kind: str, name: str, r: dict, clicks_tracked: bool = True) -> dict:
    return {'type': kind, 'name': name, 'clicks': r['clicks'] if clicks_tracked else None,
            'signups': r['signups'], 'verified': r['verified'], 'paid': r['paid'],
            'click_to_signup_pct': _pct(r['signups'], r['clicks']) if clicks_tracked else None,
            'verified_pct': _pct(r['verified'], r['signups']), 'paid_pct': _pct(r['paid'], r['verified'])}


def sources(db: Session, start: date, end: date, today: date) -> list[dict]:
    paid_ids = {uid for (uid,) in db.query(Subscription.user_id).filter(Subscription.plan.in_(PAID),
                                                                         Subscription.status == 'active')}
    items = ([('Campaign', c.code, c.name) for c in db.query(MarketingCampaign).filter(MarketingCampaign.status != 'cancelled')]
             + [('Community', c.code, c.name) for c in db.query(Community)]
             + [('Community activity', a.code, a.title) for a in db.query(CommunityActivity)
                .filter(CommunityActivity.status != 'cancelled')]
             + [('Partner', p.code, p.name) for p in db.query(Partner).filter(Partner.stage.in_(('active', 'ended')))])
    results = _code_results(db, [code for _, code, _ in items], start, end, today, paid_ids)
    rows = [_row(kind, name, results[code]) for kind, code, name in items]
    # Ambassadors: sign-ups attributed through their code (their link goes straight to the
    # site, so clicks are not counted). Names are not shown here: "Ambassador <id>".
    lo, hi = _bounds(start, end)
    per = {}
    for amb_id, uid, verified in (db.query(Referral.ambassador_id, User.id, User.is_verified)
                                  .join(User, User.id == Referral.referred_user_id)
                                  .filter(Referral.ambassador_id.isnot(None), User.created_at >= lo, User.created_at < hi)):
        bucket = per.setdefault(amb_id, {'clicks': 0, 'signups': 0, 'verified': 0, 'paid': 0})
        bucket['signups'] += 1
        bucket['verified'] += 1 if verified else 0
        bucket['paid'] += 1 if uid in paid_ids else 0
    for amb_id in sorted(per):
        if db.get(Ambassador, amb_id):
            rows.append(_row('Ambassador', f'Ambassador {amb_id}', per[amb_id], clicks_tracked=False))
    rows.sort(key=lambda r: (-r['verified'], -r['signups'], -(r['clicks'] or 0), r['type'], r['name']))
    return rows


# ── Feedback ─────────────────────────────────────────────────────────────────

def feedback(db: Session, start: date) -> dict:
    rows = db.query(UserFeedback).filter(UserFeedback.month == month_key(start)).order_by(UserFeedback.id.desc()).all()
    dist = Counter(r.rating for r in rows)
    return {
        'count': len(rows),
        'average': round(sum(r.rating for r in rows) / len(rows), 1) if rows else None,
        'distribution': [{'rating': n, 'count': dist.get(n, 0)} for n in (5, 4, 3, 2, 1)],
        'comments': [{'rating': r.rating, 'text': r.comment} for r in rows if r.comment][:FEEDBACK_MAX_COMMENTS],
    }


def can_give_feedback(db: Session, user, today: date) -> bool:
    if user.role:
        return False
    return not db.query(UserFeedback.id).filter(UserFeedback.user_id == user.id,
                                                UserFeedback.month == month_key(today)).first()


def give_feedback(db: Session, user, rating: int, comment: str | None, today: date) -> None:
    from backend.app.services.marketing import WorkflowError
    if user.role:
        raise WorkflowError('Feedback is for Baalebos users, not staff accounts.')
    if rating not in (1, 2, 3, 4, 5):
        raise ValueError('Choose a rating from 1 to 5.')
    if not can_give_feedback(db, user, today):
        raise WorkflowError('You have already shared feedback this month. Thank you!')
    text = (comment or '').strip()[:1000] or None
    db.add(UserFeedback(user_id=user.id, month=month_key(today), rating=rating, comment=text))
    try:
        db.commit()
    except Exception:                 # the unique constraint: a second request at the same moment
        db.rollback()
        raise WorkflowError('You have already shared feedback this month. Thank you!')


# ── Notes (rule-based) ───────────────────────────────────────────────────────

def notes(reg: dict, act: dict, rows: list[dict], fb: dict, overdue_partners: int) -> list[dict]:
    out = []

    def add(tone, text):
        out.append({'tone': tone, 'text': text})

    if reg['previous_month'] >= 10 and reg['change_pct'] is not None and abs(reg['change_pct']) >= 20:
        word = 'up' if reg['change_pct'] > 0 else 'down'
        add('good' if word == 'up' else 'warn',
            f"Registrations are {word} {abs(reg['change_pct'])}% on last month ({reg['total']} vs {reg['previous_month']}).")
    if reg['total'] >= 10 and reg['verified_pct'] is not None and reg['verified_pct'] < 60:
        add('warn', f"Only {reg['verified_pct']}% of {reg['total']} new accounts verified their email. "
                    'A reminder to verify could help.')
    for r in rows:
        if r['clicks'] is not None and r['clicks'] >= 50 and r['signups'] == 0:
            add('warn', f"{r['type']} \"{r['name']}\" had {r['clicks']} clicks but no sign-ups. "
                        'Check where the link lands and who it reaches.')
        elif r['signups'] >= 10 and r['verified_pct'] is not None and r['verified_pct'] < 50:
            add('warn', f"{r['type']} \"{r['name']}\": {r['signups']} sign-ups but only {r['verified_pct']}% verified.")
    best = next((r for r in rows if r['verified'] >= 5), None)
    if best:
        add('good', f"{best['type']} \"{best['name']}\" brought the most verified sign-ups this month ({best['verified']}).")
    if fb['count'] >= 10:
        low = sum(d['count'] for d in fb['distribution'] if d['rating'] <= 2)
        if fb['average'] < 3.5:
            add('warn', f"The average rating is {fb['average']} from {fb['count']} ratings. Read the comments for causes.")
        elif _pct(low, fb['count']) >= 20:
            add('warn', f"{low} of {fb['count']} ratings were 1 or 2 stars.")
    if overdue_partners:
        add('info', f"{overdue_partners} partner follow-up{'s are' if overdue_partners != 1 else ' is'} overdue "
                    '(see Partnerships).')
    if act['tracking_since'] is None:
        add('info', 'Active users are counted from the day this release goes live; nothing is counted yet.')
    elif act['last_7_days'] is None and act['daily'] and act['daily'][-1]['tracked']:
        add('info', f"Active users have been counted since {act['tracking_since']}. "
                    'The 7- and 30-day figures appear once enough days are counted.')
    return out


# ── Report ───────────────────────────────────────────────────────────────────

def report(db: Session, month: str | None, today: date) -> dict:
    start, end = parse_month(month, today)
    reg = registrations(db, start, end, today)
    act = active(db, start, end, today)
    rows = sources(db, start, end, today)
    fb = feedback(db, start)
    overdue = db.query(Partner).filter(Partner.stage != 'ended', Partner.next_follow_up < today).count() \
        if end >= today else 0
    first_user = _candidates(db).with_entities(func.min(User.created_at)).scalar()
    first_month = date(first_user.year, first_user.month, 1) if first_user else date(today.year, today.month, 1)
    choices, cursor = [], date(today.year, today.month, 1)
    while cursor >= first_month and len(choices) < 36:
        choices.append(month_key(cursor))
        cursor = _prev_month(cursor)[0]
    return {'month': month_key(start), 'label': start.strftime('%B %Y'), 'starts_on': start.isoformat(),
            'ends_on': end.isoformat(), 'today': today.isoformat(), 'is_current': end >= today, 'months': choices,
            'registrations': reg, 'active': act, 'sources': rows, 'feedback': fb,
            'notes': notes(reg, act, rows, fb, overdue)}


def _cell(value):
    """Names are typed by staff; stop a spreadsheet from reading one as a formula."""
    text = str(value)
    return "'" + text if text[:1] in ('=', '+', '-', '@', '\t', '\r') else text


def report_csv(data: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['Baalebos growth report', data['label']])
    w.writerow(['Generated', data['today'], 'All figures are counted from platform records.'])
    w.writerow([])
    reg = data['registrations']
    w.writerow(['Registrations'])
    w.writerow(['New job-seeker accounts', reg['total']])
    w.writerow(['Verified their email', reg['verified'], f"{reg['verified_pct']}%" if reg['verified_pct'] is not None else ''])
    w.writerow(['Previous month', reg['previous_month']])
    w.writerow(['New employer accounts', reg['employers']])
    w.writerow([])
    act = data['active']
    w.writerow(['Active users', 'Counted since', act['tracking_since'] or 'not yet counted'])
    w.writerow(['Date', 'Active job seekers', 'Active employers'])
    for d in act['daily']:
        w.writerow([d['date'], d['jobseekers'] if d['tracked'] else 'not tracked',
                    d['employers'] if d['tracked'] else 'not tracked'])
    w.writerow([])
    w.writerow(['Daily registrations'])
    w.writerow(['Date', 'New job-seeker accounts'])
    for d in reg['daily']:
        w.writerow([d['date'], d['count']])
    w.writerow([])
    w.writerow(['Sources (sign-ups in the month)'])
    w.writerow(['Type', 'Name', 'Clicks', 'Sign-ups', 'Verified', 'Paid', 'Click to sign-up %', 'Verified %'])
    for r in data['sources']:
        w.writerow([r['type'], _cell(r['name']), 'not tracked' if r['clicks'] is None else r['clicks'], r['signups'],
                    r['verified'], r['paid'], '' if r['click_to_signup_pct'] is None else r['click_to_signup_pct'],
                    '' if r['verified_pct'] is None else r['verified_pct']])
    w.writerow([])
    fb = data['feedback']
    w.writerow(['Feedback', 'Ratings', fb['count'], 'Average', fb['average'] if fb['average'] is not None else ''])
    for d in fb['distribution']:
        w.writerow([f"{d['rating']} stars", d['count']])
    w.writerow([])
    w.writerow(['Notes (rule-based)'])
    for n in data['notes']:
        w.writerow([_cell(n['text'])])
    return buf.getvalue()
