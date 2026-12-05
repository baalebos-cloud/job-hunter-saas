"""Offers: drafting, optional Admin approval, sending, the candidate's answer, expiry.

Rules
* Admins and Recruiters draft and send offers (``make_offers``). When the company
  switches on approval, a Recruiter's offer waits for an Admin (``approve_offers``);
  an Admin's own offer goes straight out.
* Every revision is a new row with the next version number. Sending a new version
  closes the one the candidate had (status ``revised``); older versions are kept.
* Only the candidate accepts or declines. Accepting marks the application Hired.
  A decline, an expiry or a withdrawal moves nobody: people decide what happens next.
* An offer expires at the end of its respond-by day (UTC).
"""
from __future__ import annotations

import html
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy.orm import Session

from backend.app.models.application import Application
from backend.app.models.offer import OPEN_STATUSES, Offer
from backend.app.models.user import User

PAY_PERIODS = {'year': 'per year', 'month': 'per month', 'week': 'per week', 'day': 'per day', 'hour': 'per hour'}
MAX_RESPOND_DAYS = 90
MAX_START_DAYS = 730
MAX_AMOUNT = Decimal('1000000000')
VISIBLE_TO_CANDIDATE = ('sent', 'accepted', 'declined', 'expired', 'withdrawn')
STATUS_LABELS = {'draft': 'Draft', 'awaiting_approval': 'Awaiting approval', 'sent': 'Sent', 'accepted': 'Accepted',
                 'declined': 'Declined', 'expired': 'Expired', 'withdrawn': 'Withdrawn', 'revised': 'Replaced by a newer version'}


class OfferError(ValueError):
    pass


def today() -> date:
    return datetime.utcnow().date()


def _date(value, label: str) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value or '')[:10])
    except ValueError:
        raise OfferError(f'Enter the {label} as a date.') from None


def validate(fields: dict, *, now: date | None = None) -> dict:
    """Clean offer fields (title, pay_amount, currency, pay_period, start_date, expires_on, message)."""
    from backend.app.utils.sanitize import sanitize_untrusted_text
    now = now or today()
    title = sanitize_untrusted_text(str(fields.get('title') or ''))[:200].strip()
    if len(title) < 2:
        raise OfferError('Enter the job title for the offer.')
    try:
        amount = Decimal(str(fields.get('pay_amount')).replace(',', '').strip()).quantize(Decimal('0.01'))
    except (InvalidOperation, TypeError, ValueError):
        raise OfferError('Enter the pay as a number.') from None
    if not amount.is_finite() or amount <= 0 or amount >= MAX_AMOUNT:
        raise OfferError('Enter the pay as a number greater than zero.')
    currency = str(fields.get('currency') or '').strip().upper()
    if not re.fullmatch(r'[A-Z]{3}', currency):
        raise OfferError('Choose the currency (a three-letter code such as USD or NGN).')
    period = str(fields.get('pay_period') or '')
    if period not in PAY_PERIODS:
        raise OfferError('Choose how often the pay is: per year, month, week, day or hour.')
    start = _date(fields.get('start_date'), 'start date')
    expires = _date(fields.get('expires_on'), 'respond-by date')
    if start < now or start > now + timedelta(days=MAX_START_DAYS):
        raise OfferError('The start date must be today or later, and within two years.')
    if expires < now or expires > now + timedelta(days=MAX_RESPOND_DAYS):
        raise OfferError(f'The respond-by date must be today or later, and within {MAX_RESPOND_DAYS} days.')
    if expires > start:
        raise OfferError('The respond-by date must be on or before the start date.')
    message = sanitize_untrusted_text(str(fields.get('message') or ''))[:5000].strip() or None
    return {'title': title, 'pay_amount': amount, 'currency': currency, 'pay_period': period,
            'start_date': start, 'expires_on': expires, 'message': message}


def pay_text(offer: Offer) -> str:
    amount = Decimal(offer.pay_amount)
    shown = f'{amount:,.0f}' if amount == amount.to_integral_value() else f'{amount:,.2f}'
    return f'{offer.currency} {shown} {PAY_PERIODS.get(offer.pay_period, "")}'.strip()


def date_text(value: date) -> str:
    return f'{value.day} {value.strftime("%b %Y")}'


def history(db: Session, application_id: int) -> list[Offer]:
    return (db.query(Offer).filter(Offer.application_id == application_id)
            .order_by(Offer.version.desc(), Offer.id.desc()).all())


def next_version(db: Session, application_id: int) -> int:
    latest = db.query(Offer.version).filter(Offer.application_id == application_id).order_by(Offer.version.desc()).first()
    return (latest[0] if latest else 0) + 1


def is_expired(offer: Offer, now: date | None = None) -> bool:
    return offer.status == 'sent' and offer.expires_on < (now or today())


def status_of(offer: Offer, now: date | None = None) -> str:
    """The status to show: a sent offer past its respond-by day reads as expired even before the
    scheduled tick records it (the tick does the write and emails the team)."""
    return 'expired' if is_expired(offer, now) else offer.status


def expire_due(db: Session, now: datetime | None = None) -> list[int]:
    """Mark sent offers past their respond-by day as expired. Returns their ids (caller commits)."""
    day = (now or datetime.utcnow()).date()
    rows = db.query(Offer).filter(Offer.status == 'sent', Offer.expires_on < day).all()
    for offer in rows:
        offer.status = 'expired'
        offer.responded_at = None
        offer.closed_at = now or datetime.utcnow()
        _log(db, offer, 'offer_expired', None)
    return [o.id for o in rows]


def _log(db: Session, offer: Offer, action: str, by: int | None, **extra) -> None:
    from backend.app.services import screening
    app = db.get(Application, offer.application_id)
    if app:
        screening.log(app, action, by, offer_version=offer.version, **extra)


# ── Emails ──────────────────────────────────────────────────────────────────

def _p(text: str) -> str:
    return f'<p style="color:#475569;font-size:14px;line-height:1.6;">{text}</p>'


def _first_name(app: Application) -> str:
    name = ((app.applicant_details or {}).get('full_name') or (app.user.full_name if app.user else '') or '').split()
    return html.escape(name[0]) if name else 'there'


def candidate_address(app: Application) -> str | None:
    return (app.applicant_details or {}).get('email') or (app.user.email if app.user else None)


def candidate_email(offer: Offer, app: Application, kind: str) -> tuple[str, str]:
    """(subject, html). ``kind``: new | updated | withdrawn."""
    from backend.app.core.config import settings
    from backend.app.services.support import _layout
    job = app.job
    company = (job.company if job and job.company else 'The employer')
    role = html.escape(offer.title)
    link = f'{settings.FRONTEND_URL.rstrip("/")}/applications'
    if kind == 'withdrawn':
        subject = f'Offer withdrawn: {offer.title} at {company}'
        body = (_p(f'Hi {_first_name(app)}, {html.escape(company)} has withdrawn its offer for the {role} role.')
                + _p('If you have questions, contact the employer through the details in the job posting.'))
        return subject, _layout('Offer withdrawn', body)
    rows = [('Role', role), ('Pay', html.escape(pay_text(offer))), ('Start date', date_text(offer.start_date)),
            ('Respond by', f'{date_text(offer.expires_on)} (end of day UTC)')]
    table = ''.join(f'<tr><td style="color:#64748b;padding:4px 14px 4px 0;vertical-align:top;">{k}</td>'
                    f'<td style="color:#0f172a;">{v}</td></tr>' for k, v in rows)
    lead = (f'{html.escape(company)} has updated its offer. This version replaces the earlier one.' if kind == 'updated'
            else f'{html.escape(company)} would like to offer you the {role} role.')
    note = _p(html.escape(offer.message).replace('\n', '<br>')) if offer.message else ''
    button = (f'<p style="margin:20px 0;"><a href="{html.escape(link)}" style="background:#047857;color:#ffffff;'
              f'padding:10px 18px;border-radius:10px;text-decoration:none;font-weight:600;font-size:14px;">'
              f'View and respond</a></p>')
    body = (_p(f'Hi {_first_name(app)}, {lead}') + f'<table style="font-size:14px;margin:12px 0;">{table}</table>'
            + note + button + _p('Sign in to Baalebos to accept or decline. If you do not respond by the date above, '
                                 'the offer expires.'))
    subject = f'{"Updated offer" if kind == "updated" else "Job offer"}: {offer.title} at {company}'
    return subject, _layout('Updated offer' if kind == 'updated' else 'You have a job offer', body)


def team_email(offer: Offer, app: Application, kind: str, who: str | None = None) -> tuple[str, str]:
    """(subject, html) for the hiring team. ``kind``: accepted | declined | expired | approval."""
    from backend.app.core.config import employer_url
    from backend.app.services.support import _layout
    name = (app.applicant_details or {}).get('full_name') or (app.user.full_name if app.user else 'The candidate')
    role = offer.title
    if kind == 'approval':
        subject = f'Offer awaiting your approval: {name} · {role}'
        body = _p(f'{html.escape(who or "A recruiter")} has drafted an offer for <strong>{html.escape(name)}</strong> '
                  f'({html.escape(role)}, {html.escape(pay_text(offer))}). Approve it or send it back in the employer portal.')
        title = 'Offer awaiting approval'
    else:
        verb = {'accepted': 'accepted', 'declined': 'declined', 'expired': 'did not respond to'}[kind]
        subject = f'Offer {kind}: {name} · {role}'
        body = _p(f'<strong>{html.escape(name)}</strong> {verb} the offer for {html.escape(role)} '
                  f'(version {offer.version}, {html.escape(pay_text(offer))}).')
        if kind == 'accepted':
            body += _p('They are now marked Hired in the pipeline.')
        elif kind == 'declined' and offer.response_note:
            body += _p('Their note: ' + html.escape(offer.response_note))
        else:
            body += _p('Nobody has been moved. Decide the next step in the employer portal.')
        title = f'Offer {kind}'
    body += _p(f'<a href="{html.escape(employer_url())}/hr" style="color:#047857;">Open the employer portal</a>')
    return subject, _layout(title, body)


def notify(db: Session, offer_id: int, kind: str, actor_id: int | None = None) -> int:
    """Send the emails for an event. Never raises; returns how many went out."""
    from backend.app.models.company import CompanyMember
    from backend.app.models.job import Job
    from backend.app.services.support import _deliver
    try:
        offer = db.get(Offer, offer_id)
        app = db.get(Application, offer.application_id) if offer else None
        if not offer or not app:
            return 0
        sent = 0
        if kind in ('new', 'updated', 'withdrawn'):
            to = candidate_address(app)
            if to:
                subject, body = candidate_email(offer, app, kind)
                sent += bool(_deliver(to, subject, body))
            return sent
        if kind == 'approval':
            job = db.get(Job, offer.job_id)
            admins = (db.query(User).join(CompanyMember, CompanyMember.user_id == User.id)
                      .filter(CompanyMember.company_id == job.company_id, CompanyMember.status == 'active',
                              CompanyMember.role == 'admin').all()) if job and job.company_id else []
            actor = db.get(User, actor_id) if actor_id else None
            who = (actor.full_name or actor.email.split('@')[0]) if actor else None
            for admin in admins:
                subject, body = team_email(offer, app, 'approval', who)
                sent += bool(_deliver(admin.email, subject, body))
            return sent
        recipients = {uid for uid in (offer.sent_by, offer.created_by) if uid}
        for user in db.query(User).filter(User.id.in_(recipients or [-1])):
            subject, body = team_email(offer, app, kind)
            sent += bool(_deliver(user.email, subject, body))
        return sent
    except Exception:  # noqa: BLE001 - an email failure never undoes the offer action
        return 0


# ── Views ───────────────────────────────────────────────────────────────────

def view(offer: Offer, users: dict[int, User] | None = None) -> dict:
    users = users or {}

    def person(uid):
        user = users.get(uid)
        return (user.full_name or user.email.split('@')[0]) if user else None
    status = status_of(offer)
    return {'id': offer.id, 'application_id': offer.application_id, 'version': offer.version, 'status': status,
            'status_label': STATUS_LABELS.get(status, status), 'title': offer.title,
            'pay_amount': str(offer.pay_amount), 'currency': offer.currency, 'pay_period': offer.pay_period,
            'pay': pay_text(offer), 'start_date': offer.start_date.isoformat(), 'expires_on': offer.expires_on.isoformat(),
            'message': offer.message, 'created_at': offer.created_at.isoformat() + 'Z', 'created_by': person(offer.created_by),
            'submitted_by': person(offer.submitted_by), 'approved_by': person(offer.approved_by),
            'sent_at': offer.sent_at.isoformat() + 'Z' if offer.sent_at else None, 'sent_by': person(offer.sent_by),
            'responded_at': offer.responded_at.isoformat() + 'Z' if offer.responded_at else None,
            'response_note': offer.response_note, 'is_open': status in OPEN_STATUSES}


def candidate_view(offer: Offer) -> dict:
    """What the candidate sees: no internal names or approval details."""
    return {'id': offer.id, 'status': status_of(offer), 'title': offer.title, 'pay': pay_text(offer),
            'start_date': offer.start_date.isoformat(), 'expires_on': offer.expires_on.isoformat(),
            'start_text': date_text(offer.start_date), 'expires_text': date_text(offer.expires_on),
            'message': offer.message if offer.status != 'withdrawn' else None,
            'can_respond': offer.status == 'sent' and not is_expired(offer),
            'responded_at': offer.responded_at.isoformat() + 'Z' if offer.responded_at else None}


def latest_for_candidate(db: Session, application_id: int) -> Offer | None:
    return (db.query(Offer).filter(Offer.application_id == application_id, Offer.status.in_(VISIBLE_TO_CANDIDATE))
            .order_by(Offer.version.desc(), Offer.id.desc()).first())
