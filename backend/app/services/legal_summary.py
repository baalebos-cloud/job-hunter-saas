"""Legal monthly summary: totals only, for one calendar month (UTC).

Nothing here returns a name, an email, a matter title or the other side of a
matter. Figures come from the records themselves (dates and statuses), from
matter history for "at month end" states, and from the audit log for events
that leave no other trace (documents sent back, unconfirmed requests deleted).

``AUDIT_AREAS`` lists every legal area and the audit action names it writes.
``backend/test/test_legal_summary.py`` checks that every route that changes
legal data writes an audit event, so this table cannot fall behind silently.
"""
from __future__ import annotations

import csv
import io
from datetime import date, datetime

from sqlalchemy import and_, func, not_, or_
from sqlalchemy.orm import Session

from backend.app.models.audit import AuditLog
from backend.app.models.compliance import ComplianceItem, FeatureSignoff
from backend.app.models.legal import LegalDocumentVersion as Doc
from backend.app.models.legal_matter import LegalMatter, LegalMatterEvent
from backend.app.models.privacy_request import PrivacyRequest
from backend.app.services import legal_matters, privacy_requests

AUDIT_AREAS = [
    {'area': 'Legal documents', 'prefixes': ('legal.',), 'exclude': ('legal.matter_',),
     'actions': 'save draft, submit, withdraw, approve, send back, publish, cancel schedule, scheduled go-live'},
    {'area': 'Compliance', 'prefixes': ('compliance.', 'feature_signoff.'), 'exclude': (),
     'actions': 'add / edit register item, add suggested items, feature sign-off'},
    {'area': 'Privacy requests', 'prefixes': ('privacy.', 'billing.cancelled_on_erasure'), 'exclude': (),
     'actions': 'log, assign, extend, refuse, complete, public request, confirm, download, export, erasure, '
                'automatic deletion'},
    {'area': 'Legal matters', 'prefixes': ('legal.matter_',), 'exclude': (),
     'actions': 'open, update, note, close, reopen, hold, delete, file upload, file download'},
]


def month_bounds(month: str | None, today: date | None = None) -> tuple[datetime, datetime, str]:
    """'YYYY-MM' (default: this month) -> [start, end) as naive UTC datetimes."""
    today = today or datetime.utcnow().date()
    if month:
        try:
            year, mon = (int(p) for p in month.split('-'))
            start = datetime(year, mon, 1)
        except (ValueError, TypeError):
            raise ValueError('Use a month like 2026-11.')
        if start.date() > today:
            raise ValueError('That month has not started yet.')
    else:
        start = datetime(today.year, today.month, 1)
    end = datetime(start.year + (start.month == 12), start.month % 12 + 1, 1)
    return start, end, start.strftime('%Y-%m')


def _in(column, start, end):
    return (column >= start) & (column < end)


def _audit_count(db: Session, start, end, prefix: str) -> int:
    return db.query(func.count(AuditLog.id)).filter(
        AuditLog.kind == 'event', AuditLog.action.like(f'{prefix}%'), _in(AuditLog.ts, start, end)).scalar() or 0


def _documents(db: Session, start, end, now) -> dict:
    published = db.query(Doc).filter(Doc.published_at.isnot(None), _in(Doc.published_at, start, end)).all()
    return {
        'published': len(published),
        'published_material': sum(1 for d in published if d.material),
        'approved': db.query(Doc).filter(Doc.approved_at.isnot(None), _in(Doc.approved_at, start, end)).count(),
        'sent_back': _audit_count(db, start, end, 'legal.sent_back'),
        'in_review_now': db.query(Doc).filter(Doc.status == 'in_review').count(),
    }


def _privacy(db: Session, start, end) -> dict:
    received = db.query(PrivacyRequest).filter(PrivacyRequest.verified_at.isnot(None),
                                               _in(PrivacyRequest.verified_at, start, end)).all()
    closed = db.query(PrivacyRequest).filter(PrivacyRequest.closed_at.isnot(None),
                                             _in(PrivacyRequest.closed_at, start, end)).all()
    on_time = sum(1 for r in closed if r.due_on is None or r.closed_at.date() <= r.due_on)
    end_day = end.date()
    overdue = db.query(PrivacyRequest).filter(
        PrivacyRequest.verified_at.isnot(None), PrivacyRequest.verified_at < end,
        (PrivacyRequest.closed_at.is_(None)) | (PrivacyRequest.closed_at >= end),
        PrivacyRequest.due_on < end_day).count()
    purged = db.query(AuditLog.details).filter(AuditLog.kind == 'event', AuditLog.action == 'privacy.requests_purged',
                                               _in(AuditLog.ts, start, end)).all()
    return {
        'received': len(received),
        'received_by_kind': {k: sum(1 for r in received if r.kind == k) for k in privacy_requests.KINDS},
        'closed': len(closed), 'closed_on_time': on_time, 'closed_late': len(closed) - on_time,
        'completed': sum(1 for r in closed if r.status == 'completed'),
        'refused': sum(1 for r in closed if r.status == 'refused'),
        'extended': db.query(PrivacyRequest).filter(PrivacyRequest.extended_at.isnot(None),
                                                    _in(PrivacyRequest.extended_at, start, end)).count(),
        'open_overdue_at_month_end': overdue,
        'unconfirmed_expired': sum(int((d or {}).get('unverified') or 0) for (d,) in purged),
    }


def _deleted_matters(db: Session, start) -> list[dict]:
    """Matters deleted on or after ``start``, from the lifecycle kept in their deletion
    audit event, so months before a deletion keep the same totals."""
    out = []
    for (details,) in (db.query(AuditLog.details).filter(AuditLog.kind == 'event',
                                                           AuditLog.action == 'legal.matter_deleted',
                                                           AuditLog.ts >= start)):
        life = (details or {}).get('lifecycle')
        if not life:
            continue        # deleted before lifecycles were recorded
        try:
            out.append({'ref': details.get('ref'), 'kind': life['kind'],
                        'opened_at': datetime.fromisoformat(life['opened_at']),
                        'events': [(a, datetime.fromisoformat(t)) for a, t in life['events']]})
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _matters(db: Session, start, end) -> dict:
    opened = [(m.kind, m.created_at) for m in db.query(LegalMatter).filter(_in(LegalMatter.created_at, start, end))]
    events = [(f'm{matter_id}', action, at) for matter_id, action, at in
              db.query(LegalMatterEvent.matter_id, LegalMatterEvent.action, LegalMatterEvent.at)
              .join(LegalMatter, LegalMatter.id == LegalMatterEvent.matter_id)
              .filter(LegalMatterEvent.at < end, LegalMatterEvent.action.in_(legal_matters.LIFECYCLE))]
    for gone in _deleted_matters(db, start):
        if start <= gone['opened_at'] < end:
            opened.append((gone['kind'], gone['opened_at']))
        events += [(f"d{gone['ref']}", action, at) for action, at in gone['events'] if at < end]
    events.sort(key=lambda e: e[2])
    is_open, on_hold = {}, {}
    for key, action, _ in events:
        if action in ('opened', 'reopened'):
            is_open[key] = True
        elif action == 'closed':
            is_open[key] = False
        elif action in ('hold_placed', 'hold_lifted'):
            on_hold[key] = action == 'hold_placed'
    in_month = lambda action: sum(1 for _, a, at in events if a == action and at >= start)  # noqa: E731
    return {
        'opened': len(opened),
        'opened_by_kind': {k: sum(1 for kind, _ in opened if kind == k) for k in legal_matters.KINDS},
        'closed': in_month('closed'),
        'open_at_month_end': sum(1 for v in is_open.values() if v),
        'on_hold_at_month_end': sum(1 for v in on_hold.values() if v),
        'files_downloaded': in_month('file_downloaded'),
    }


def _compliance(db: Session, start, end, today: date) -> dict:
    items = db.query(ComplianceItem).all()
    statuses = ('compliant', 'in_progress', 'at_risk', 'not_assessed')
    decisions = dict(db.query(FeatureSignoff.decision, func.count(FeatureSignoff.id))
                     .filter(_in(FeatureSignoff.decided_at, start, end)).group_by(FeatureSignoff.decision).all())
    return {
        'items_now': len(items),
        'by_status_now': {s: sum(1 for i in items if i.status == s) for s in statuses},
        'reviews_past_date_now': sum(1 for i in items if i.review_date and i.review_date < today),
        'signoffs': {d: int(decisions.get(d, 0)) for d in ('approved', 'rejected', 'withdrawn')},
    }


def _coverage(db: Session, start, end) -> list[dict]:
    rows = []
    for area in AUDIT_AREAS:
        query = db.query(func.count(AuditLog.id)).filter(AuditLog.kind == 'event', _in(AuditLog.ts, start, end))
        query = query.filter(or_(*[AuditLog.action.like(f'{p}%') for p in area['prefixes']]))
        if area['exclude']:
            query = query.filter(and_(*[not_(AuditLog.action.like(f'{p}%')) for p in area['exclude']]))
        rows.append({'area': area['area'], 'actions': area['actions'], 'logged': True,
                     'events': query.scalar() or 0})
    return rows


def summary(db: Session, month: str | None = None, today: date | None = None) -> dict:
    today = today or datetime.utcnow().date()
    start, end, label = month_bounds(month, today)
    return {
        'month': label, 'month_label': start.strftime('%B %Y'), 'current_month': end.date() > today,
        'documents': _documents(db, start, end, today),
        'privacy': _privacy(db, start, end),
        'matters': _matters(db, start, end),
        'compliance': _compliance(db, start, end, today),
        'audit_coverage': _coverage(db, start, end),
    }


def months_available(db: Session, today: date | None = None) -> list[str]:
    """This month back to the earliest month with any legal record (at most 36)."""
    today = today or datetime.utcnow().date()
    earliest = [db.query(func.min(c)).scalar() for c in (Doc.updated_at, PrivacyRequest.received_at,
                                                         LegalMatter.created_at, FeatureSignoff.decided_at)]
    first = min([d for d in earliest if d] or [datetime(today.year, today.month, 1)])
    out, y, m = [], today.year, today.month
    while (y, m) >= (first.year, first.month) and len(out) < 36:
        out.append(f'{y:04d}-{m:02d}')
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out


def to_csv(data: dict) -> str:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(['section', 'measure', data['month']])
    d, p, m, c = data['documents'], data['privacy'], data['matters'], data['compliance']
    rows = [
        ('Legal documents', 'Published', d['published']),
        ('Legal documents', 'Published with material changes (users notified)', d['published_material']),
        ('Legal documents', 'Approved', d['approved']),
        ('Legal documents', 'Sent back for changes', d['sent_back']),
        ('Legal documents', 'In review now', d['in_review_now']),
        ('Privacy requests', 'Received (confirmed)', p['received']),
        *[('Privacy requests', f'Received: {privacy_requests.KINDS[k]}', v) for k, v in p['received_by_kind'].items()],
        ('Privacy requests', 'Closed', p['closed']),
        ('Privacy requests', 'Closed on time', p['closed_on_time']),
        ('Privacy requests', 'Closed late', p['closed_late']),
        ('Privacy requests', 'Refused', p['refused']),
        ('Privacy requests', 'Deadline extended', p['extended']),
        ('Privacy requests', 'Open and overdue at month end', p['open_overdue_at_month_end']),
        ('Privacy requests', 'Unconfirmed public requests deleted', p['unconfirmed_expired']),
        ('Legal matters', 'Opened', m['opened']),
        *[('Legal matters', f'Opened: {legal_matters.KINDS[k]}', v) for k, v in m['opened_by_kind'].items()],
        ('Legal matters', 'Closed', m['closed']),
        ('Legal matters', 'Open at month end', m['open_at_month_end']),
        ('Legal matters', 'On legal hold at month end', m['on_hold_at_month_end']),
        ('Legal matters', 'Files downloaded', m['files_downloaded']),
        ('Compliance', 'Register items (now)', c['items_now']),
        *[('Compliance', f'Register items {s.replace("_", " ")} (now)', v) for s, v in c['by_status_now'].items()],
        ('Compliance', 'Reviews past their date (now)', c['reviews_past_date_now']),
        *[('Compliance', f'Feature sign-offs {k}', v) for k, v in c['signoffs'].items()],
        *[('Audit coverage', f'{r["area"]}: audit events', r['events']) for r in data['audit_coverage']],
    ]
    for row in rows:
        w.writerow(row)
    return out.getvalue()
