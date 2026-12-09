"""Data-subject request queue (Legal console > Privacy requests).

Intake
  * profile: the signed-in person; counts as verified at once.
  * public:  anyone, by email; the clock starts only when they click the link we send.
  * staff:   a request that arrived by email or post, logged by someone with privacy:manage.

Deadline: 30 days from verification (GDPR Art. 12(3)); it may be extended once by
up to two further months, with a reason that is sent to the person.

On close (completed or refused) the email, the person's message and the
verification token are wiped. Closed requests are deleted after RETENTION_YEARS.
"""
import html
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.models.privacy_request import PrivacyRequest, PrivacyRequestEvent
from backend.app.models.user import User

KINDS = {'access': 'Copy of my data', 'erasure': 'Delete my account', 'rectification': 'Correct my data',
         'objection': 'Stop marketing or object to processing'}
SOURCES = {'profile': 'Profile', 'public': 'Public form', 'staff': 'Logged by staff'}
STATUSES = {'awaiting_verification': 'Awaiting verification', 'verified': 'Verified', 'in_progress': 'In progress',
            'completed': 'Completed', 'refused': 'Refused'}
OPEN = ('verified', 'in_progress')
DEADLINE_DAYS = 30
EXTENSION_DAYS = 60            # "two further months"
VERIFY_HOURS = 48
EXPORT_DAYS = 7
RETENTION_YEARS = 3
UNVERIFIED_DAYS = 30           # unconfirmed public requests are dropped after this
REMINDER_DAYS = (7, 2)


class WorkflowError(ValueError):
    """The action does not fit the request's current state (HTTP 409)."""


# ── Helpers ─────────────────────────────────────────────────────────────────

def ref(req: PrivacyRequest) -> str:
    return f'PR-{req.id:04d}'


def _now(now=None) -> datetime:
    return now or datetime.utcnow()


def _clean(value, limit: int, field: str, required: bool = False, minimum: int = 0) -> str | None:
    text = ' '.join(str(value or '').split()) if field != 'details' else str(value or '').strip()
    if required and len(text) < max(1, minimum):
        raise ValueError(f'{field.capitalize()} must be at least {max(1, minimum)} characters.')
    if len(text) > limit:
        raise ValueError(f'{field.capitalize()} must be {limit} characters or fewer.')
    return text or None


def _kind(kind: str) -> str:
    if kind not in KINDS:
        raise ValueError('Choose a request type.')
    return kind


def _event(db: Session, req: PrivacyRequest, action: str, user_id: int | None = None, note: str | None = None):
    db.add(PrivacyRequestEvent(request_id=req.id, user_id=user_id, action=action, note=note))


def _identity(req: PrivacyRequest, email: str):
    from backend.app.services.audit import actor_hash, redact_email
    req.email = email
    req.email_masked = redact_email(email)
    req.subject_hash = actor_hash(email)


def _start_clock(req: PrivacyRequest, now: datetime, received: date | None = None):
    req.status = 'verified'
    req.verified_at = now
    req.due_on = (received or now.date()) + timedelta(days=DEADLINE_DAYS)


def _account_for(db: Session, email: str) -> User | None:
    canonical = email.strip().lower()
    return (db.query(User).filter(func.lower(User.email) == canonical).first()
            or db.query(User).filter(User.email_canonical == canonical).first())


def _normal_email(email: str) -> str:
    email = (email or '').strip()
    if len(email) > 254 or '@' not in email or ' ' in email or email.startswith('@') or email.endswith('@'):
        raise ValueError('Enter a valid email address.')
    return email


def can_handle(db: Session, user: User | None) -> bool:
    from backend.app.dependencies.roles import role_permissions
    return bool(user and user.is_verified and not user.suspended_at
                and 'privacy:manage' in role_permissions(db, user.role))


def handlers(db: Session) -> list[User]:
    from backend.app.dependencies.roles import role_permissions
    roles = [r for (r,) in db.query(User.role).filter(User.role.isnot(None)).distinct()
             if 'privacy:manage' in role_permissions(db, r)]
    if not roles:
        return []
    return (db.query(User).filter(User.role.in_(roles), User.is_verified.is_(True), User.suspended_at.is_(None))
            .order_by(User.full_name, User.id).all())


# ── Emails to the person ────────────────────────────────────────────────────

def _site() -> str:
    from backend.app.core.config import settings
    return settings.FRONTEND_URL.rstrip('/')


def _p(text: str) -> str:
    return f'<p style="color:#475569;font-size:14px;line-height:1.6;">{text}</p>'


def _send(to: str | None, title: str, body: str) -> bool:
    from backend.app.services.support import _deliver, _layout
    if not to:
        return False
    return bool(_deliver(to, f'{title} · Baalebos', _layout(title, body)))


def verification_email(req: PrivacyRequest, raw_token: str) -> tuple[str, str]:
    link = f'{_site()}/privacy/verify?token={raw_token}'
    body = (_p(f'We received a privacy request from this email address: <strong>{html.escape(KINDS[req.kind])}</strong>.')
            + _p(f'To protect your data, we only act on it once you confirm the request is yours. '
                 f'The link works for {VERIFY_HOURS} hours.')
            + f'<p><a href="{html.escape(link)}" style="display:inline-block;background:#0f172a;color:#fff;'
              f'padding:10px 16px;border-radius:10px;text-decoration:none;font-weight:600;">Confirm my request</a></p>'
            + _p('If you did not ask for this, ignore this email and nothing will happen.'))
    return 'Confirm your privacy request', body


def _deadline_line(req: PrivacyRequest) -> str:
    return f'We will answer by <strong>{req.due_on:%d %B %Y}</strong>.' if req.due_on else ''


def received_email(req: PrivacyRequest) -> tuple[str, str]:
    return ('We received your privacy request',
            _p(f'Your request <strong>{ref(req)}</strong> ({html.escape(KINDS[req.kind])}) is with our privacy team. '
               + _deadline_line(req))
            + _p('You can follow it in your profile under Privacy requests.'))


def extension_email(req: PrivacyRequest) -> tuple[str, str]:
    return ('We need more time for your privacy request',
            _p(f'Your request <strong>{ref(req)}</strong> ({html.escape(KINDS[req.kind])}) needs more time. '
               f'The law allows us to extend the deadline once. The new date is '
               f'<strong>{req.due_on:%d %B %Y}</strong>.')
            + _p(f'Reason: {html.escape(req.extension_reason or "")}'))


def refusal_email(req: PrivacyRequest) -> tuple[str, str]:
    return ('Your privacy request',
            _p(f'We cannot complete your request <strong>{ref(req)}</strong> ({html.escape(KINDS[req.kind])}).')
            + _p(f'Reason: {html.escape(req.outcome_note or "")}')
            + _p('You can reply to this email to ask us about it, or complain to your data protection authority.'))


def completion_email(req: PrivacyRequest, export_token: str | None = None, erased: bool = False) -> tuple[str, str]:
    parts = [_p(f'Your request <strong>{ref(req)}</strong> ({html.escape(KINDS[req.kind])}) is complete.')]
    if export_token:
        link = f'{_site()}/privacy/download?token={export_token}'
        parts.append(_p(f'Download a copy of your data here. The link works once and expires in {EXPORT_DAYS} days.'))
        parts.append(f'<p><a href="{html.escape(link)}" style="display:inline-block;background:#0f172a;color:#fff;'
                     f'padding:10px 16px;border-radius:10px;text-decoration:none;font-weight:600;">Download my data</a></p>')
    if erased:
        parts.append(_p('Your account and the data linked to it have been deleted. If you had a paid plan, '
                        'it was cancelled first, so you will not be charged again.'))
    if req.outcome_note:
        parts.append(_p(html.escape(req.outcome_note)))
    return 'Your privacy request is complete', ''.join(parts)


# ── Intake ──────────────────────────────────────────────────────────────────

def create_from_profile(db: Session, user: User, kind: str, details: str | None, now=None) -> PrivacyRequest:
    kind = _kind(kind)
    details = _clean(details, 4000, 'details')
    if kind in ('rectification', 'objection') and not details:
        raise ValueError('Tell us what you would like us to change or stop.')
    if db.query(PrivacyRequest).filter(PrivacyRequest.user_id == user.id, PrivacyRequest.kind == kind,
                                       PrivacyRequest.status.in_(OPEN)).first():
        raise WorkflowError('You already have an open request of this type. We will answer it first.')
    now = _now(now)
    req = PrivacyRequest(kind=kind, source='profile', user_id=user.id, details=details, received_at=now)
    _identity(req, user.email)
    _start_clock(req, now)
    db.add(req)
    db.flush()
    # No user id on the event: staff see the requester as a masked email only, never their name.
    _event(db, req, 'received', None, 'From the profile; signed in, so identity is confirmed.')
    db.commit()
    _send(req.email, *received_email(req))
    return req


def create_public(db: Session, email: str, kind: str, details: str | None, now=None) -> None:
    """Never reveals whether an account exists; the caller shows the same message either way."""
    from backend.app.services.auth_service import new_opaque_token
    kind, email = _kind(kind), _normal_email(email)
    details = _clean(details, 4000, 'details')
    now = _now(now)
    from backend.app.services.audit import actor_hash
    req = (db.query(PrivacyRequest).filter(PrivacyRequest.subject_hash == actor_hash(email), PrivacyRequest.kind == kind,
                                           PrivacyRequest.status == 'awaiting_verification').first())
    if req is None:
        req = PrivacyRequest(kind=kind, source='public', status='awaiting_verification', received_at=now)
        _identity(req, email)
        db.add(req)
        db.flush()
        _event(db, req, 'received', None, 'From the public form; waiting for the person to confirm their email.')
    req.details = details or req.details
    raw, hashed = new_opaque_token()
    req.verify_token_hash, req.verify_expires_at = hashed, now + timedelta(hours=VERIFY_HOURS)
    db.commit()
    _send(req.email, *verification_email(req, raw))


def verify(db: Session, raw_token: str, now=None) -> PrivacyRequest:
    from backend.app.services.auth_service import hash_token
    now = _now(now)
    req = db.query(PrivacyRequest).filter(PrivacyRequest.verify_token_hash == hash_token(raw_token or '')).first()
    if not req or req.status != 'awaiting_verification':
        raise WorkflowError('This link is not valid or was already used.')
    if req.verify_expires_at and req.verify_expires_at < now:
        raise WorkflowError('This link has expired. Send the request again to get a new one.')
    req.verify_token_hash, req.verify_expires_at = None, None
    account = _account_for(db, req.email or '')
    req.user_id = account.id if account else None
    _start_clock(req, now)
    _event(db, req, 'verified', None, 'The person confirmed their email address.')
    db.commit()
    _send(req.email, *received_email(req))
    return req


def create_by_staff(db: Session, staff: User, email: str, kind: str, details: str | None,
                    received_on: date | None = None, now=None) -> PrivacyRequest:
    kind, email = _kind(kind), _normal_email(email)
    details = _clean(details, 4000, 'details')
    now = _now(now)
    if received_on and (received_on > now.date() or received_on < now.date() - timedelta(days=DEADLINE_DAYS)):
        raise ValueError('The received date must be within the last 30 days.')
    account = _account_for(db, email)
    req = PrivacyRequest(kind=kind, source='staff', user_id=account.id if account else None, details=details,
                         created_by=staff.id, received_at=now)
    _identity(req, email)
    _start_clock(req, now, received_on)
    db.add(req)
    db.flush()
    _event(db, req, 'received', staff.id, 'Logged by staff after checking the person\'s identity.')
    db.commit()
    _send(req.email, *received_email(req))
    return req


# ── Handling ────────────────────────────────────────────────────────────────

def _open(db: Session, request_id: int, lock: bool = True) -> PrivacyRequest:
    q = db.query(PrivacyRequest).filter(PrivacyRequest.id == request_id)
    req = (q.with_for_update() if lock else q).first()
    if not req:
        raise LookupError('Request not found.')
    if req.status not in OPEN:
        raise WorkflowError('Only open, verified requests can be changed.')
    return req


def assign(db: Session, request_id: int, owner_id: int, actor: User) -> PrivacyRequest:
    req = _open(db, request_id)
    owner = db.get(User, owner_id)
    if not can_handle(db, owner):
        raise ValueError('The owner must be someone who handles privacy requests.')
    req.owner_id = owner.id
    req.status = 'in_progress'
    _event(db, req, 'assigned', actor.id, f'Assigned to {owner.full_name or "a team member"}.')
    db.commit()
    return req


def extend(db: Session, request_id: int, reason: str, actor: User) -> PrivacyRequest:
    reason = _clean(reason, 500, 'reason', required=True, minimum=10)
    req = _open(db, request_id)
    if req.extended_at:
        raise WorkflowError('The deadline has already been extended once.')
    req.extended_at = datetime.utcnow()
    req.extension_reason = reason
    req.due_on = req.due_on + timedelta(days=EXTENSION_DAYS)
    req.reminded_7_for = req.reminded_2_for = None
    _event(db, req, 'extended', actor.id, reason)
    db.commit()
    _send(req.email, *extension_email(req))
    return req


def _close(db: Session, req: PrivacyRequest, status: str, note: str | None, actor: User | None):
    req.status = status
    req.outcome_note = note
    req.closed_at = datetime.utcnow()
    req.email = None
    req.details = None
    req.verify_token_hash = req.verify_expires_at = None
    _event(db, req, status, actor.id if actor else None, note)


def refuse(db: Session, request_id: int, reason: str, actor: User) -> PrivacyRequest:
    reason = _clean(reason, 1000, 'reason', required=True, minimum=10)
    req = _open(db, request_id)
    to = req.email
    req.outcome_note = reason
    subject, body = refusal_email(req)
    _close(db, req, 'refused', reason, actor)
    db.commit()
    _send(to, subject, body)
    return req


def complete(db: Session, request_id: int, note: str | None, actor: User, request=None) -> PrivacyRequest:
    """Fulfil the request. Access sends a one-time download link; erasure cancels any paid plan
    in Stripe and then deletes the account; correction and objection record what was done."""
    from backend.app.services.auth_service import new_opaque_token
    note = _clean(note, 1000, 'note')
    req = _open(db, request_id)
    account = db.get(User, req.user_id) if req.user_id else None
    if req.kind in ('rectification', 'objection') and not note:
        raise ValueError('Write what was changed or stopped. The person receives this note.')
    if not account and not note:
        raise ValueError('No account matches this request. Write a note for the person, for example that we hold no data about them.')
    to = req.email
    export_token, erased = None, False
    if req.kind == 'access' and account:
        export_token, hashed = new_opaque_token()
        req.export_token_hash = hashed
        req.export_expires_at = datetime.utcnow() + timedelta(days=EXPORT_DAYS)
    if req.kind == 'erasure' and account:
        if account.role == 'super_admin':
            raise WorkflowError('Remove the super_admin role before erasing this account.')
        db.commit()  # release the row lock; erasure runs its own transaction
        from backend.app.routes.privacy import erase_and_revoke
        erase_and_revoke(request, db, account, requested_by='privacy_request')
        req = db.get(PrivacyRequest, request_id)
        erased = True
    req.outcome_note = note
    subject, body = completion_email(req, export_token, erased)
    _close(db, req, 'completed', note, actor)
    db.commit()
    _send(to, subject, body)
    return req


def download(db: Session, raw_token: str, now=None) -> dict:
    from backend.app.services.auth_service import hash_token
    from backend.app.services.privacy import export_user_data
    now = _now(now)
    req = (db.query(PrivacyRequest).filter(PrivacyRequest.export_token_hash == hash_token(raw_token or ''))
           .with_for_update().first())
    if not req or req.export_downloaded_at:
        raise WorkflowError('This download link is not valid or was already used.')
    if req.export_expires_at and req.export_expires_at < now:
        raise WorkflowError('This download link has expired. Make a new request from your profile.')
    account = db.get(User, req.user_id) if req.user_id else None
    if not account:
        raise WorkflowError('This account no longer exists, so there is no data to download.')
    req.export_downloaded_at = now
    req.export_token_hash = None
    _event(db, req, 'downloaded', None, 'The person downloaded their data.')
    db.commit()
    return export_user_data(db, account)


# ── Views ───────────────────────────────────────────────────────────────────

def _names(db: Session, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    return {u.id: (u.full_name or 'Team member') for u in db.query(User).filter(User.id.in_(ids))} if ids else {}


def view(db: Session, req: PrivacyRequest, names: dict[int, str], today: date) -> dict:
    from backend.app.models.subscription import Subscription
    days_left = (req.due_on - today).days if req.due_on and req.status in OPEN else None
    paid = None
    if req.user_id and req.status in OPEN:
        sub = db.query(Subscription).filter(Subscription.user_id == req.user_id).first()
        if sub and (sub.plan or 'free') != 'free' and sub.status in ('active', 'past_due'):
            paid = {'plan': sub.plan, 'status': sub.status, 'in_stripe': bool(sub.stripe_sub_id)}
    return {'id': req.id, 'ref': ref(req), 'kind': req.kind, 'kind_label': KINDS[req.kind],
            'source': req.source, 'source_label': SOURCES[req.source],
            'status': req.status, 'status_label': STATUSES[req.status],
            'requester': req.email_masked, 'has_account': bool(req.user_id),
            'details': req.details if req.status in OPEN else None,
            'received_at': req.received_at.isoformat() if req.received_at else None,
            'verified_at': req.verified_at.isoformat() if req.verified_at else None,
            'due_on': req.due_on.isoformat() if req.due_on else None, 'days_left': days_left,
            'extended': bool(req.extended_at), 'extension_reason': req.extension_reason,
            'owner_id': req.owner_id, 'owner': names.get(req.owner_id),
            'outcome_note': req.outcome_note,
            'closed_at': req.closed_at.isoformat() if req.closed_at else None,
            'paid_plan': paid}


def list_requests(db: Session, today: date | None = None) -> dict:
    today = today or datetime.utcnow().date()
    since = datetime.utcnow() - timedelta(days=90)
    rows = (db.query(PrivacyRequest)
            .filter((PrivacyRequest.status.in_(OPEN + ('awaiting_verification',)))
                    | (PrivacyRequest.closed_at >= since))
            .all())
    names = _names(db, [r.owner_id for r in rows])
    order = {'in_progress': 0, 'verified': 0, 'awaiting_verification': 1, 'completed': 2, 'refused': 2}
    rows.sort(key=lambda r: (order[r.status], r.due_on or date.max, -(r.id or 0)))
    items = [view(db, r, names, today) for r in rows]
    open_items = [i for i in items if i['status'] in OPEN]
    return {'items': items, 'summary': {
        'open': len(open_items),
        'due_soon': sum(1 for i in open_items if 0 <= i['days_left'] <= 7),
        'overdue': sum(1 for i in open_items if i['days_left'] < 0),
        'awaiting_verification': sum(1 for i in items if i['status'] == 'awaiting_verification'),
        'closed_90_days': sum(1 for i in items if i['status'] in ('completed', 'refused')),
    }, 'handlers': [{'id': u.id, 'name': u.full_name or 'Team member'} for u in handlers(db)],
       'kinds': KINDS}


def timeline(db: Session, request_id: int) -> list[dict]:
    events = (db.query(PrivacyRequestEvent).filter(PrivacyRequestEvent.request_id == request_id)
              .order_by(PrivacyRequestEvent.at, PrivacyRequestEvent.id).all())
    names = _names(db, [e.user_id for e in events])
    return [{'at': e.at.isoformat(), 'action': e.action, 'by': names.get(e.user_id), 'note': e.note} for e in events]


def mine(db: Session, user: User) -> list[dict]:
    rows = (db.query(PrivacyRequest).filter(PrivacyRequest.user_id == user.id)
            .order_by(PrivacyRequest.received_at.desc()).limit(50).all())
    return [{'ref': ref(r), 'kind': r.kind, 'kind_label': KINDS[r.kind], 'status': r.status,
             'status_label': STATUSES[r.status], 'received_at': r.received_at.isoformat(),
             'due_on': r.due_on.isoformat() if r.due_on else None, 'outcome_note': r.outcome_note} for r in rows]


# ── Automation: reminders and retention ─────────────────────────────────────

def reminder_email(req: PrivacyRequest, today: date) -> tuple[str, str]:
    days = (req.due_on - today).days
    when = (f'was due on {req.due_on:%d %B %Y}' if days < 0 else 'is due today' if days == 0
            else f'is due on {req.due_on:%d %B %Y} ({days} day{"s" if days != 1 else ""} from now)')
    body = (_p(f'Privacy request <strong>{ref(req)}</strong> ({html.escape(KINDS[req.kind])}) {when}.')
            + _p('Open it in the console under Privacy requests.')
            + f'<p><a href="{html.escape(_site())}/admin" style="color:#047857;">Open the console</a></p>')
    return f'Privacy request due: {ref(req)}', body


def send_reminders(db: Session, now=None) -> int:
    """Email the owner (or everyone who handles requests, if unassigned) 7 and 2 days
    before the deadline, once per deadline. Never raises."""
    today = _now(now).date()
    sent = 0
    try:
        team = None
        rows = db.query(PrivacyRequest).filter(PrivacyRequest.status.in_(OPEN), PrivacyRequest.due_on.isnot(None)).all()
        for req in rows:
            days = (req.due_on - today).days
            due_2 = days <= REMINDER_DAYS[1] and req.reminded_2_for != req.due_on
            due_7 = days <= REMINDER_DAYS[0] and req.reminded_7_for != req.due_on
            if not (due_2 or due_7):
                continue
            owner = db.get(User, req.owner_id) if req.owner_id else None
            if owner and can_handle(db, owner):
                recipients = [owner]
            else:
                team = team if team is not None else handlers(db)
                recipients = team
            subject, body = reminder_email(req, today)
            for person in recipients:
                sent += int(_send(person.email, subject.replace(' · Baalebos', ''), body))
            req.reminded_7_for = req.due_on
            if due_2:
                req.reminded_2_for = req.due_on
        db.commit()
    except Exception:  # noqa: BLE001 - reminders must not stop the automation tick
        db.rollback()
    return sent


def purge(db: Session, now=None) -> dict:
    """Delete closed requests after RETENTION_YEARS and unconfirmed ones after UNVERIFIED_DAYS;
    drop expired download tokens."""
    now = _now(now)
    closed = db.query(PrivacyRequest).filter(
        PrivacyRequest.status.in_(('completed', 'refused')),
        PrivacyRequest.closed_at < now - timedelta(days=365 * RETENTION_YEARS)).delete(synchronize_session=False)
    unverified = db.query(PrivacyRequest).filter(
        PrivacyRequest.status == 'awaiting_verification',
        PrivacyRequest.received_at < now - timedelta(days=UNVERIFIED_DAYS)).delete(synchronize_session=False)
    expired = db.query(PrivacyRequest).filter(
        PrivacyRequest.export_token_hash.isnot(None), PrivacyRequest.export_expires_at < now).update(
        {PrivacyRequest.export_token_hash: None}, synchronize_session=False)
    db.commit()
    if closed or unverified:
        from backend.app.services.audit import record_event
        record_event('privacy.requests_purged', details={'closed': closed, 'unverified': unverified})
    return {'closed': closed, 'unverified': unverified, 'expired_links': expired}
