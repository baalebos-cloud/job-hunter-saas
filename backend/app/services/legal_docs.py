"""Legal documents: starter text, the review workflow, publishing and change notices.

Workflow for each document's working copy::

    draft --submit--> in_review --approve--> approved --publish--> published --(next version)--> archived
                        |  ^ withdraw / reject     | withdraw
                        v  |                        v
                        draft                       draft

* People with ``legal:manage`` edit drafts and submit them.
* ``legal:approve`` approves or sends back. Whoever wrote or submitted a version
  cannot approve it: a second person always checks.
* ``legal:publish`` publishes any approved document; ``legal:publish_privacy``
  publishes approved privacy documents only.

No legal text is generated here. New documents without bundled starter text stay
off the site until a person publishes the text their counsel wrote.
"""
from __future__ import annotations

import html
import re
from datetime import datetime, timedelta
from pathlib import Path


DOCS = {   # slug -> default title (order = footer order)
    'terms': 'Terms & Conditions',
    'privacy': 'Privacy Policy',
    'cookies': 'Cookie Policy',
    'refunds': 'Refund Policy',
    'acceptable-use': 'Acceptable Use Policy',
    'employer-terms': 'Employer Terms',
    'ai-use': 'AI Use Notice',
    'dpa': 'Data Processing Addendum',
}
# Documents the Privacy & Data Protection Officer may publish (after approval).
PRIVACY_DOCS = ('privacy', 'cookies', 'ai-use', 'dpa')
# Who a material change is sent to. Everything else goes to every member.
EMPLOYER_DOCS = ('employer-terms', 'dpa')
DATA = Path(__file__).resolve().parents[1] / 'data' / 'legal'
MAX_BODY = 60_000
STATUS_LABELS = {'draft': 'Draft', 'in_review': 'In review', 'approved': 'Approved',
                 'published': 'Published', 'archived': 'Archived'}
NOTICE_BATCH = 200
NOTICE_MAX_AGE = timedelta(days=90)    # banners stop after this


class WorkflowError(ValueError):
    """A step that does not fit the document's current state (HTTP 409)."""


def has_starter(slug: str) -> bool:
    return (DATA / f'{slug}.md').is_file()


def starter(slug: str) -> tuple[str, str]:
    if not has_starter(slug):
        return DOCS[slug], ''
    text = (DATA / f'{slug}.md').read_text(encoding='utf-8')
    first, _, rest = text.partition('\n')
    return (first.lstrip('# ').strip() or DOCS[slug]), rest.strip()


def _iso(value):
    return value.isoformat() + 'Z' if value else None


def _model():
    from backend.app.models.legal import LegalDocumentVersion
    return LegalDocumentVersion


def live(db, slug: str):
    V = _model()
    return (db.query(V).filter(V.slug == slug, V.status == 'published')
            .order_by(V.version.desc(), V.id.desc()).first())


def working(db, slug: str):
    from backend.app.models.legal import WORKING
    V = _model()
    return (db.query(V).filter(V.slug == slug, V.status.in_(WORKING)).order_by(V.id.desc()).first())


def _working_for_update(db, slug: str):
    """The working copy, locked so two people acting at once cannot both move it."""
    from backend.app.models.legal import WORKING
    V = _model()
    return (db.query(V).filter(V.slug == slug, V.status.in_(WORKING)).order_by(V.id.desc())
            .populate_existing().with_for_update().first())


# ── Public pages ─────────────────────────────────────────────────────────────

def public_view(db, slug: str) -> dict | None:
    """What visitors see: the live version, else the starter draft (flagged), else nothing."""
    row = live(db, slug)
    if row:
        return {'slug': slug, 'title': row.title, 'body': row.body, 'version': row.version,
                'published_at': _iso(row.published_at), 'effective_at': _iso(row.effective_at or row.published_at),
                'draft': False}
    if not has_starter(slug):
        return None
    title, body = starter(slug)
    return {'slug': slug, 'title': title, 'body': body, 'version': None, 'published_at': None,
            'effective_at': None, 'draft': True}


# ── Console ─────────────────────────────────────────────────────────────────

def can_publish(slug: str, permissions: set[str]) -> bool:
    return 'legal:publish' in permissions or ('legal:publish_privacy' in permissions and slug in PRIVACY_DOCS)


def _names(db, ids) -> dict[int, str]:
    """Staff first names for the history (no email addresses)."""
    from backend.app.models.user import User
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {u.id: ((u.full_name or '').strip() or 'A teammate') for u in db.query(User).filter(User.id.in_(ids))}


def console_view(db, slug: str, user=None, permissions: set[str] | None = None) -> dict:
    V = _model()
    permissions = permissions or set()
    published, work = live(db, slug), working(db, slug)
    current = work or published
    title, body = (current.title, current.body) if current else starter(slug)
    history = (db.query(V).filter(V.slug == slug, V.status.in_(('published', 'archived')))
               .order_by(V.version.desc()).limit(30).all())
    rows = history + ([work] if work else [])
    names = _names(db, [i for r in rows for i in (r.edited_by, r.submitted_by, r.approved_by, r.published_by)])
    status = work.status if work else None
    uid = getattr(user, 'id', None)
    own = bool(work and uid and uid in (work.edited_by, work.submitted_by))
    return {
        'slug': slug, 'title': title, 'body': body,
        'has_starter': has_starter(slug), 'privacy_document': slug in PRIVACY_DOCS,
        'status': status, 'status_label': STATUS_LABELS.get(status) if status else None,
        'has_draft': work is not None,
        'published_version': published.version if published else None,
        'published_at': _iso(published.published_at) if published else None,
        'effective_at': _iso((published.effective_at or published.published_at)) if published else None,
        'working': None if not work else {
            'id': work.id, 'status': work.status, 'updated_at': _iso(work.updated_at),
            'edited_by': names.get(work.edited_by), 'submitted_by': names.get(work.submitted_by),
            'submitted_at': _iso(work.submitted_at), 'approved_by': names.get(work.approved_by),
            'approved_at': _iso(work.approved_at), 'review_note': work.review_note,
            'scheduled_for': _iso(work.scheduled_for), 'note': work.note, 'material': bool(work.material),
            'effective_at': _iso(work.effective_at)},
        'draft_updated_at': _iso(work.updated_at) if work and work.status == 'draft' else None,
        'can': {
            'edit': 'legal:manage' in permissions and status in (None, 'draft'),
            'submit': 'legal:manage' in permissions and status == 'draft',
            'withdraw': 'legal:manage' in permissions and status in ('in_review', 'approved'),
            'approve': 'legal:approve' in permissions and status == 'in_review' and not own,
            'reject': 'legal:approve' in permissions and status == 'in_review',
            'publish': can_publish(slug, permissions) and status == 'approved' and not (work and work.scheduled_for),
            'cancel_schedule': can_publish(slug, permissions) and status == 'approved' and bool(work and work.scheduled_for),
        },
        'own_version': own,
        'history': [{'version': h.version, 'status': h.status, 'published_at': _iso(h.published_at),
                     'effective_at': _iso(h.effective_at or h.published_at), 'note': h.note,
                     'material': bool(h.material), 'edited_by': names.get(h.edited_by),
                     'approved_by': names.get(h.approved_by), 'published_by': names.get(h.published_by)}
                    for h in history],
    }


def clean(title: str, body: str) -> tuple[str, str]:
    title = re.sub(r'\s+', ' ', (title or '')).strip()[:120]
    body = (body or '').replace('\x00', '').replace('\r\n', '\n').strip()
    if len(title) < 3:
        raise ValueError('Give the document a title.')
    if len(body) < 50:
        raise ValueError('The document is too short to publish.')
    if len(body) > MAX_BODY:
        raise ValueError(f'Keep the document under {MAX_BODY:,} characters.')
    return title, body


def save_draft(db, slug: str, title: str, body: str, user_id: int):
    V = _model()
    title, body = clean(title, body)
    row = _working_for_update(db, slug)
    if row is not None and row.status != 'draft':
        raise WorkflowError('This version is in review. Withdraw it to make changes.')
    row = row or V(slug=slug, status='draft', title=title, body=body)
    row.title, row.body, row.edited_by, row.updated_at = title, body, user_id, datetime.utcnow()
    db.add(row)
    return row


def submit(db, slug: str, user_id: int):
    row = _working_for_update(db, slug)
    if row is None or row.status != 'draft':
        raise WorkflowError('There is no draft to submit. Save your changes first.')
    now = datetime.utcnow()
    row.status, row.submitted_by, row.submitted_at, row.review_note, row.updated_at = 'in_review', user_id, now, None, now
    return row


def withdraw(db, slug: str, user_id: int):
    row = _working_for_update(db, slug)
    if row is None or row.status not in ('in_review', 'approved'):
        raise WorkflowError('Only a version in review or approved can be withdrawn.')
    _back_to_draft(row)
    return row


def _back_to_draft(row, note: str | None = None):
    row.status, row.approved_by, row.approved_at, row.scheduled_for = 'draft', None, None, None
    row.submitted_by, row.submitted_at, row.review_note = None, None, note
    row.updated_at = datetime.utcnow()


def approve(db, slug: str, user_id: int):
    row = _working_for_update(db, slug)
    if row is None or row.status != 'in_review':
        raise WorkflowError('There is no version waiting for review.')
    if user_id in (row.edited_by, row.submitted_by):
        raise WorkflowError('You wrote or submitted this version, so a second person must approve it.')
    now = datetime.utcnow()
    row.status, row.approved_by, row.approved_at, row.review_note, row.updated_at = 'approved', user_id, now, None, now
    return row


def reject(db, slug: str, user_id: int, note: str):
    note = re.sub(r'\s+', ' ', (note or '')).strip()[:500]
    if len(note) < 3:
        raise ValueError('Say what needs to change so the author can fix it.')
    row = _working_for_update(db, slug)
    if row is None or row.status != 'in_review':
        raise WorkflowError('There is no version waiting for review.')
    _back_to_draft(row, note)
    return row


def publish(db, slug: str, user_id: int, note: str = '', material: bool = False,
            effective_at: datetime | None = None, scheduled_for: datetime | None = None, now: datetime | None = None):
    """Publish the approved version now, or schedule it. Returns (row, went_live)."""
    now = now or datetime.utcnow()
    row = _working_for_update(db, slug)
    if row is None or row.status != 'approved':
        raise WorkflowError('Only an approved version can be published.')
    if row.scheduled_for:
        raise WorkflowError('This version is already scheduled. Cancel the schedule to change it.')
    if scheduled_for and scheduled_for <= now - timedelta(minutes=1):
        raise ValueError('Choose a publishing time in the future.')
    if scheduled_for and scheduled_for > now + timedelta(days=366):
        raise ValueError('Schedule publishing within the next 12 months.')
    if effective_at and effective_at < (scheduled_for or now) - timedelta(days=1):
        raise ValueError('The effective date cannot be before the version goes live.')
    row.note = (note or '').strip()[:255] or None
    row.material, row.effective_at, row.published_by = bool(material), effective_at, user_id
    if scheduled_for and scheduled_for > now + timedelta(minutes=1):
        row.scheduled_for, row.updated_at = scheduled_for, now
        return row, False
    _go_live(db, row, now)
    return row, True


def cancel_schedule(db, slug: str):
    row = _working_for_update(db, slug)
    if row is None or row.status != 'approved' or not row.scheduled_for:
        raise WorkflowError('Nothing is scheduled for this document.')
    row.scheduled_for, row.updated_at = None, datetime.utcnow()
    return row


def _go_live(db, row, now: datetime):
    from sqlalchemy import func
    V = _model()
    for previous in db.query(V).filter(V.slug == row.slug, V.status == 'published', V.id != row.id):
        previous.status = 'archived'
    latest = db.query(func.max(V.version)).filter(V.slug == row.slug, V.version.isnot(None)).scalar() or 0
    row.status, row.version, row.published_at, row.scheduled_for = 'published', latest + 1, now, None
    row.effective_at = row.effective_at or now
    row.updated_at = now
    if not row.material:
        row.notice_done_at = now


def publish_due(db, now: datetime | None = None) -> list:
    """Publish approved versions whose scheduled time has come (run by the automation tick)."""
    V = _model()
    now = now or datetime.utcnow()
    due = (db.query(V).filter(V.status == 'approved', V.scheduled_for.isnot(None), V.scheduled_for <= now)
           .order_by(V.scheduled_for).with_for_update().all())
    for row in due:
        _go_live(db, row, now)
    return due


# ── Notices to members ──────────────────────────────────────────────────────

def _audience(query, slug: str):
    from backend.app.models.user import User
    return query.filter(User.is_hr.is_(True)) if slug in EMPLOYER_DOCS else query


def notices_for(db, user, now: datetime | None = None) -> list[dict]:
    """Material changes published since this member joined that they have not closed."""
    from backend.app.models.legal import LegalNoticeDismissal
    V = _model()
    now = now or datetime.utcnow()
    rows = (db.query(V).filter(V.status == 'published', V.material.is_(True),
                               V.published_at >= now - NOTICE_MAX_AGE).order_by(V.published_at.desc()).all())
    if not rows:
        return []
    closed = {d for (d,) in db.query(LegalNoticeDismissal.version_id).filter(LegalNoticeDismissal.user_id == user.id)}
    joined = user.created_at or datetime.min
    return [{'id': r.id, 'slug': r.slug, 'title': r.title, 'version': r.version, 'note': r.note,
             'effective_at': _iso(r.effective_at or r.published_at)}
            for r in rows
            if r.id not in closed and r.published_at > joined
            and (r.slug not in EMPLOYER_DOCS or getattr(user, 'is_hr', False))]


def dismiss(db, user_id: int, version_id: int) -> bool:
    from backend.app.models.legal import LegalNoticeDismissal
    V = _model()
    row = db.get(V, version_id)
    if row is None or row.status != 'published':
        return False
    exists = db.query(LegalNoticeDismissal).filter_by(user_id=user_id, version_id=version_id).first()
    if not exists:
        db.add(LegalNoticeDismissal(user_id=user_id, version_id=version_id))
    return True


def notice_email(row) -> tuple[str, str]:
    from backend.app.services.support import _layout, _link
    effective = (row.effective_at or row.published_at)
    when = f'{effective.day} {effective.strftime("%B %Y")}'
    note = (f'<p style="color:#475569;font-size:14px;line-height:1.6;"><strong>What changed:</strong> '
            f'{html.escape(row.note)}</p>' if row.note else '')
    body = (f'<p style="color:#475569;font-size:14px;line-height:1.6;">We have updated our '
            f'<strong>{html.escape(row.title)}</strong>. Version {row.version} takes effect on {when}.</p>{note}'
            f'<p style="margin:20px 0 0;"><a href="{_link("/legal/" + row.slug)}" style="background:#059669;color:#fff;'
            f'text-decoration:none;font-weight:600;padding:11px 18px;border-radius:10px;display:inline-block;">'
            f'Read the {html.escape(row.title)}</a></p>'
            f'<p style="color:#94a3b8;font-size:12px;margin-top:18px;">You are receiving this because you have a '
            f'Baalebos account. This is a service notice, not marketing.</p>')
    return f'We updated our {row.title}', _layout(f'Our {row.title} has changed', body)


def send_notices(db, now: datetime | None = None, limit: int = NOTICE_BATCH) -> int:
    """Email members about material changes, a batch per tick. Never raises."""
    from backend.app.models.user import User
    from backend.app.services.support import _deliver
    V = _model()
    now = now or datetime.utcnow()
    sent = 0
    pending = (db.query(V).filter(V.status.in_(('published', 'archived')), V.material.is_(True),
                                  V.notice_done_at.is_(None)).order_by(V.published_at).all())
    for row in pending:
        budget = limit - sent
        if budget <= 0:
            break
        query = db.query(User.id, User.email).filter(
            User.id > (row.notice_sent_through or 0), User.is_verified.is_(True), User.suspended_at.is_(None),
            User.created_at < row.published_at)
        batch = _audience(query, row.slug).order_by(User.id).limit(budget).all()
        if not batch:
            row.notice_done_at = now
            continue
        subject, body = notice_email(row)
        for user_id, email in batch:
            if _deliver(email, subject, body):
                sent += 1
            row.notice_sent_through = user_id
        db.commit()
    db.commit()
    return sent

