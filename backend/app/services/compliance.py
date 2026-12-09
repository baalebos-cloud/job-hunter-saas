"""Compliance register and feature sign-offs (Legal console).

Register: each obligation has an owner from the Legal team, a status, a review
date and the features it covers. Every change is kept with who made it. The app
never sets a status by itself; "Suggested entries" only adds names, marked
Not assessed, for counsel to fill in.

Sign-offs: a feature listed in ``GATED`` stays off for every company until General
Counsel or the Compliance Officer approves it. If an approval is withdrawn, no new
use can start; work already under way (for example an interview a candidate was
sent) can still be finished, and the Admins of companies that had it on are told.
"""
import html
import re
from datetime import date, datetime

from sqlalchemy.orm import Session

from backend.app.models.compliance import ComplianceChange, ComplianceItem, FeatureSignoff
from backend.app.models.user import User

STATUSES = {'not_assessed': 'Not assessed', 'in_progress': 'In progress', 'at_risk': 'At risk',
            'compliant': 'Compliant'}
FEATURES = {'ai_interviews': 'Written AI interviews', 'offers': 'Offers', 'analytics': 'Analytics',
            'resume_ai': 'Resume AI', 'job_alerts': 'Job alerts', 'payments': 'Payments'}
# Features that need a legal sign-off before any company can turn them on.
GATED = {'ai_interviews': 'Written AI interviews (employer portal)',
         'ambassador_applications': 'Campus ambassador applications (public page)'}
# What each sign-off means, shown to the person deciding.
GATE_TEXT = {
    'ai_interviews': {
        'pending': 'Until it is approved, company Admins see the switch greyed out with “Waiting for Baalebos legal '
                   'review”, and the server refuses it.',
        'approved': 'Feature approved. Companies can now turn it on.',
        'withdraw': 'No company can send new interviews after this. Interviews already sent can still be finished. '
                    'The Admins of companies that have it turned on will be emailed.',
        'withdrawn': 'Approval withdrawn. Nothing new can be sent; the Admins of companies using it were emailed.'},
    'ambassador_applications': {
        'pending': 'Until it is approved, the public application page says applications are not open, and the server '
                   'refuses applications. It collects students’ names, emails, schools, countries and motivations: '
                   'check the privacy notice covers this before approving.',
        'approved': 'Approved. The public ambassador application page is now open.',
        'withdraw': 'The public application page closes at once. Applications already received stay in the review '
                    'queue and existing ambassadors are not affected.',
        'withdrawn': 'Approval withdrawn. The public application page is closed.'},
}
DECISIONS = ('approved', 'rejected', 'withdrawn')
# Names (and the law they refer to) only. Counsel writes the substance; status starts at Not assessed.
SUGGESTED = [
    ('EU AI Act', 'Regulation (EU) 2024/1689', ['ai_interviews', 'resume_ai']),
    ('NYC Local Law 144 (automated employment decision tools)', 'New York City Local Law 144 of 2021',
     ['ai_interviews']),
    ('GDPR', 'Regulation (EU) 2016/679', ['ai_interviews', 'resume_ai', 'analytics', 'job_alerts', 'payments']),
    ('Nigeria Data Protection Act 2023', 'Nigeria Data Protection Act 2023',
     ['ai_interviews', 'resume_ai', 'analytics', 'job_alerts', 'payments']),
    ('Employment law for offers', None, ['offers']),
    ('Cookies and analytics consent', None, ['analytics']),
]
REMINDER_DAYS = (14, 3)
MAX_EVIDENCE = 20
_URL = re.compile(r'^https?://\S+$', re.I)


class WorkflowError(ValueError):
    """The action does not fit the current state (HTTP 409)."""


# ── Register ────────────────────────────────────────────────────────────────

def can_own(db: Session, user: User | None) -> bool:
    from backend.app.dependencies.roles import role_permissions
    return bool(user and user.is_verified and 'compliance:read' in role_permissions(db, user.role))


def owners(db: Session) -> list[dict]:
    """People who can own an entry (anyone with compliance:read). Names only."""
    from backend.app.dependencies.roles import role_permissions
    roles = [r for (r,) in db.query(User.role).filter(User.role.isnot(None)).distinct()
             if 'compliance:read' in role_permissions(db, r)]
    rows = db.query(User).filter(User.role.in_(roles or ['-']), User.is_verified.is_(True)).order_by(User.full_name)
    return [{'id': u.id, 'name': u.full_name or 'Unnamed member'} for u in rows]


def _clean_text(value, limit: int, field: str, required: bool = False):
    value = (value or '').strip() if isinstance(value, str) or value is None else None
    if value is None:
        raise ValueError(f'{field} must be text.')
    if required and len(value) < 3:
        raise ValueError(f'{field} needs at least 3 characters.')
    if len(value) > limit:
        raise ValueError(f'{field} can be at most {limit} characters.')
    return value or None


def _clean(db: Session, data: dict, partial: bool) -> dict:
    out = {}
    if 'title' in data or not partial:
        out['title'] = _clean_text(data.get('title'), 200, 'Title', required=True)
    if 'source' in data:
        out['source'] = _clean_text(data.get('source'), 300, 'Source')
    if 'notes' in data:
        out['notes'] = _clean_text(data.get('notes'), 10000, 'Notes')
    if 'status' in data:
        if data['status'] not in STATUSES:
            raise ValueError('Choose a valid status.')
        out['status'] = data['status']
    if 'review_date' in data:
        value = data['review_date']
        if value in (None, ''):
            out['review_date'] = None
        else:
            try:
                out['review_date'] = value if isinstance(value, date) else date.fromisoformat(str(value))
            except ValueError as exc:
                raise ValueError('Review date must be a date (YYYY-MM-DD).') from exc
    if 'features' in data:
        features = data['features'] or []
        if not isinstance(features, list) or any(f not in FEATURES for f in features):
            raise ValueError('Choose features from the list.')
        out['features'] = [f for f in FEATURES if f in features]
    if 'evidence' in data:
        evidence = data['evidence'] or []
        if not isinstance(evidence, list) or len(evidence) > MAX_EVIDENCE:
            raise ValueError(f'Add at most {MAX_EVIDENCE} evidence links.')
        cleaned = []
        for link in evidence:
            url = (link or {}).get('url', '').strip() if isinstance(link, dict) else ''
            label = (link.get('label') or '').strip()[:120] if isinstance(link, dict) else ''
            if not _URL.match(url) or len(url) > 1000:
                raise ValueError('Each evidence link must be a web address starting with http:// or https://.')
            cleaned.append({'label': label or url, 'url': url})
        out['evidence'] = cleaned
    if 'owner_id' in data:
        owner_id = data['owner_id']
        if owner_id in (None, ''):
            out['owner_id'] = None
        else:
            owner = db.get(User, int(owner_id))
            if not can_own(db, owner):
                raise ValueError('The owner must be a member of the Legal team.')
            out['owner_id'] = owner.id
    return out


def _plain(value):
    return value.isoformat() if isinstance(value, date) else value


def create(db: Session, data: dict, user_id: int) -> ComplianceItem:
    fields = _clean(db, data, partial=False)
    fields.setdefault('status', 'not_assessed')
    now = datetime.utcnow()
    item = ComplianceItem(**{'features': [], 'evidence': [], **fields}, created_by=user_id, created_at=now,
                          updated_at=now)
    db.add(item)
    db.flush()
    db.add(ComplianceChange(item_id=item.id, user_id=user_id, at=now,
                            changes={'created': True, **{k: [None, _plain(v)] for k, v in fields.items()}}))
    return item


def update(db: Session, item_id: int, data: dict, user_id: int) -> ComplianceItem:
    item = (db.query(ComplianceItem).filter(ComplianceItem.id == item_id)
            .populate_existing().with_for_update().first())
    if not item:
        raise LookupError('Entry not found.')
    fields = _clean(db, data, partial=True)
    changes = {}
    for key, value in fields.items():
        old = getattr(item, key)
        if old != value:
            changes[key] = [_plain(old), _plain(value)]
            setattr(item, key, value)
    if changes:
        item.updated_at = datetime.utcnow()
        db.add(ComplianceChange(item_id=item.id, user_id=user_id, at=item.updated_at, changes=changes))
    return item


def add_suggested(db: Session, user_id: int) -> int:
    """Add the suggested entries that are not in the register yet (matched by title)."""
    present = {t.lower() for (t,) in db.query(ComplianceItem.title)}
    added = 0
    for title, source, features in SUGGESTED:
        if title.lower() not in present:
            create(db, {'title': title, 'source': source, 'features': features}, user_id)
            added += 1
    return added


def _names(db: Session, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    return {u.id: (u.full_name or 'Unnamed member') for u in db.query(User).filter(User.id.in_(ids or [-1]))}


def item_view(item: ComplianceItem, names: dict[int, str], today: date) -> dict:
    days_left = (item.review_date - today).days if item.review_date else None
    return {
        'id': item.id, 'title': item.title, 'source': item.source,
        'owner_id': item.owner_id, 'owner_name': names.get(item.owner_id),
        'status': item.status, 'status_label': STATUSES.get(item.status, item.status),
        'review_date': item.review_date.isoformat() if item.review_date else None,
        'days_left': days_left, 'overdue': days_left is not None and days_left < 0,
        'features': list(item.features or []), 'notes': item.notes, 'evidence': list(item.evidence or []),
        'updated_at': item.updated_at,
    }


def list_items(db: Session, today: date | None = None) -> list[dict]:
    today = today or datetime.utcnow().date()
    items = db.query(ComplianceItem).all()
    names = _names(db, (i.owner_id for i in items))
    views = [item_view(i, names, today) for i in items]
    # Overdue first, then the nearest review date, then undated entries by title.
    views.sort(key=lambda v: (not v['overdue'], v['days_left'] is None, v['days_left'] or 0, v['title'].lower()))
    return views


def history(db: Session, item_id: int) -> list[dict]:
    rows = (db.query(ComplianceChange).filter(ComplianceChange.item_id == item_id)
            .order_by(ComplianceChange.at.desc(), ComplianceChange.id.desc()).limit(200).all())
    owner_ids = {v for r in rows for v in ((r.changes or {}).get('owner_id') or [])}
    names = _names(db, {r.user_id for r in rows} | owner_ids)
    out = []
    for r in rows:
        changes = dict(r.changes or {})
        if 'owner_id' in changes:     # show names, never ids
            changes['owner'] = [names.get(v) if v else None for v in changes.pop('owner_id')]
        out.append({'at': r.at, 'by': names.get(r.user_id), 'changes': changes})
    return out


# ── Reminders ───────────────────────────────────────────────────────────────

def reminder_email(item: ComplianceItem, today: date) -> tuple[str, str]:
    from backend.app.core.config import settings
    from backend.app.services.support import _layout
    days = (item.review_date - today).days
    when = (f'was due for review on {item.review_date:%d %B %Y}' if days < 0
            else 'is due for review today' if days == 0
            else f'is due for review on {item.review_date:%d %B %Y} ({days} day{"s" if days != 1 else ""} from now)')
    title = html.escape(item.title)
    link = f'{settings.FRONTEND_URL.rstrip("/")}/admin'
    body = (f'<p style="color:#475569;font-size:14px;line-height:1.6;">The compliance entry '
            f'<strong>{title}</strong>, which you own, {when}.</p>'
            f'<p style="color:#475569;font-size:14px;line-height:1.6;">Current status: '
            f'{html.escape(STATUSES.get(item.status, item.status))}. Review it in the Legal console under Compliance.</p>'
            f'<p><a href="{html.escape(link)}" style="color:#047857;">Open the console</a></p>')
    return f'Compliance review due: {item.title}', _layout('Compliance review due', body)


def send_reminders(db: Session, now: datetime | None = None) -> int:
    """Email owners 14 and 3 days before an entry's review date (once per date). Never raises."""
    from backend.app.services.support import _deliver
    today = (now or datetime.utcnow()).date()
    sent = 0
    try:
        rows = (db.query(ComplianceItem, User).join(User, User.id == ComplianceItem.owner_id)
                .filter(ComplianceItem.review_date.isnot(None)).all())
        for item, owner in rows:
            days = (item.review_date - today).days
            due_3 = days <= 3 and item.reminded_3_for != item.review_date
            due_14 = days <= 14 and item.reminded_14_for != item.review_date
            if not (due_3 or due_14):
                continue
            if owner.email and not owner.suspended_at:
                subject, body = reminder_email(item, today)
                sent += int(bool(_deliver(owner.email, subject, body)))
            # One email covers both thresholds when the date is already close.
            item.reminded_14_for = item.review_date
            if due_3:
                item.reminded_3_for = item.review_date
        db.commit()
    except Exception:  # noqa: BLE001 - reminders must not stop the automation tick
        db.rollback()
    return sent


# ── Feature sign-offs ───────────────────────────────────────────────────────

def _latest(db: Session, feature: str) -> FeatureSignoff | None:
    return (db.query(FeatureSignoff).filter(FeatureSignoff.feature == feature)
            .order_by(FeatureSignoff.id.desc()).first())


def feature_approved(db: Session, feature: str) -> bool:
    """False for a gated feature without a standing approval; True for every other feature."""
    if feature not in GATED:
        return True
    latest = _latest(db, feature)
    return bool(latest and latest.decision == 'approved')


def decide(db: Session, feature: str, decision: str, user_id: int, note: str | None = None,
           item_ids: list[int] | None = None) -> FeatureSignoff:
    if feature not in GATED:
        raise LookupError('Unknown feature.')
    if decision not in DECISIONS:
        raise ValueError('Unknown decision.')
    # Serialise decisions on the same feature.
    db.query(FeatureSignoff).filter(FeatureSignoff.feature == feature).with_for_update().all()
    latest = _latest(db, feature)
    current = latest.decision if latest else 'pending'
    note = (note or '').strip()
    if len(note) > 1000:
        raise ValueError('Notes can be at most 1000 characters.')
    if decision == 'approved' and current == 'approved':
        raise WorkflowError('This feature is already approved.')
    if decision == 'rejected' and current == 'approved':
        raise WorkflowError('This feature is approved. Withdraw the approval instead.')
    if decision == 'withdrawn' and current != 'approved':
        raise WorkflowError('Only an approved feature can have its approval withdrawn.')
    if decision in ('rejected', 'withdrawn') and len(note) < 3:
        raise ValueError('Explain the decision in the notes (at least 3 characters).')
    ids = sorted({int(i) for i in (item_ids or [])})
    if ids:
        found = {i for (i,) in db.query(ComplianceItem.id).filter(ComplianceItem.id.in_(ids))}
        if found != set(ids):
            raise ValueError('One of the linked register entries no longer exists.')
    row = FeatureSignoff(feature=feature, decision=decision, note=note or None, item_ids=ids, decided_by=user_id,
                         decided_at=datetime.utcnow())
    db.add(row)
    db.flush()
    return row


def signoff_view(db: Session, feature: str) -> dict:
    from backend.app.models.company import Company
    rows = (db.query(FeatureSignoff).filter(FeatureSignoff.feature == feature)
            .order_by(FeatureSignoff.id.desc()).limit(100).all())
    names = _names(db, (r.decided_by for r in rows))
    item_ids = {i for r in rows for i in (r.item_ids or [])}
    titles = {i.id: i.title for i in db.query(ComplianceItem).filter(ComplianceItem.id.in_(item_ids or [-1]))}
    turned_on = 0
    usage = None
    if feature == 'ai_interviews':
        turned_on = db.query(Company).filter(Company.ai_interviews_enabled.is_(True)).count()
        usage = f"{turned_on} compan{'y has' if turned_on == 1 else 'ies have'} turned it on."
    elif feature == 'ambassador_applications':
        from backend.app.models.ambassador import AmbassadorApplication
        received = db.query(AmbassadorApplication).count()
        usage = f"{received} application{'' if received == 1 else 's'} received."
    return {
        'feature': feature, 'label': GATED[feature], 'status': rows[0].decision if rows else 'pending',
        'companies_turned_on': turned_on, 'usage': usage, 'text': GATE_TEXT[feature],
        'history': [{'id': r.id, 'decision': r.decision, 'note': r.note, 'by': names.get(r.decided_by),
                     'at': r.decided_at,
                     'items': [{'id': i, 'title': titles.get(i, 'Deleted entry')} for i in (r.item_ids or [])]}
                    for r in rows],
    }


def withdrawal_email(feature: str, note: str) -> tuple[str, str]:
    from backend.app.core.config import employer_url
    from backend.app.services.support import _layout
    label = GATED[feature]
    body = (f'<p style="color:#475569;font-size:14px;line-height:1.6;">Baalebos has paused <strong>'
            f'{html.escape(label)}</strong> for every company while our legal team reviews it.</p>'
            '<p style="color:#475569;font-size:14px;line-height:1.6;">New interviews cannot be sent for now. '
            'Candidates who already received one can still finish it, and their answers stay in the portal.</p>'
            f'<p><a href="{html.escape(employer_url())}/hr" style="color:#047857;">Open the employer portal</a></p>')
    return f'{label} paused', _layout(f'{label} paused', body)


def notify_withdrawal(db: Session, feature: str, note: str) -> int:
    """Email the Admins of companies that had the feature on. Never raises."""
    from backend.app.models.company import Company, CompanyMember
    from backend.app.services.support import _deliver
    if feature != 'ai_interviews':
        return 0
    sent = 0
    try:
        rows = (db.query(User.email).join(CompanyMember, CompanyMember.user_id == User.id)
                .join(Company, Company.id == CompanyMember.company_id)
                .filter(Company.ai_interviews_enabled.is_(True), CompanyMember.role == 'admin',
                        CompanyMember.status == 'active').distinct().all())
        subject, body = withdrawal_email(feature, note)
        for (email,) in rows:
            if email:
                sent += int(bool(_deliver(email, subject, body)))
    except Exception:  # noqa: BLE001 - an email failure never undoes the decision
        pass
    return sent
