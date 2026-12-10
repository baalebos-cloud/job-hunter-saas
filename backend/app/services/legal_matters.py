"""Legal matters: the Legal department's own work queue.

Matters are visible only to people with ``matters:read``. Only members of the
Legal department can be assigned. Notes and history are append-only; closing
needs an outcome note. A legal hold (``matters:admin``) blocks deletion, and
only a closed matter without a hold can be deleted.

Files use the resume storage settings: a private S3 bucket with KMS when
``RESUME_S3_BUCKET`` is set, otherwise the bytes stay in the row. A SHA-256
checksum is verified on every download and every download is recorded.
"""
from __future__ import annotations

import hashlib
import io
import logging
import os
import re
import uuid
import zipfile
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from backend.app.models.legal_matter import LegalMatter, LegalMatterEvent, LegalMatterFile
from backend.app.models.user import User
from backend.app.services import resume_storage as storage

logger = logging.getLogger(__name__)

KINDS = {
    'contract_review': 'Contract review',
    'partner_agreement': 'Partner agreement',
    'takedown': 'Takedown',
    'dispute': 'Dispute',
    'other': 'Other',
}
PRIORITIES = {'low': 'Low', 'normal': 'Normal', 'high': 'High', 'urgent': 'Urgent'}
STATUSES = {'open': 'Open', 'in_progress': 'In progress', 'waiting': 'Waiting on the other side', 'closed': 'Closed'}
OPEN_STATUSES = ('open', 'in_progress', 'waiting')
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_FILES_PER_MATTER = 50
FILE_TYPES = {
    'pdf': ('application/pdf', '.pdf'),
    'docx': ('application/vnd.openxmlformats-officedocument.wordprocessingml.document', '.docx'),
    'png': ('image/png', '.png'),
    'jpg': ('image/jpeg', '.jpg'),
}


class WorkflowError(ValueError):
    """The action does not fit the matter's current state (HTTP 409)."""


def ref(matter: LegalMatter) -> str:
    return f'LM-{matter.id:04d}'


def _event(db: Session, matter: LegalMatter, action: str, user_id: int | None, note: str | None = None):
    db.add(LegalMatterEvent(matter_id=matter.id, user_id=user_id, action=action, note=note))


def _clean(text: str | None, limit: int) -> str | None:
    text = (text or '').strip()
    return text[:limit] if text else None


def _require(text: str | None, limit: int, what: str) -> str:
    value = _clean(text, limit)
    if not value:
        raise ValueError(f'{what} is required.')
    return value


def _check(value: str, allowed: dict, what: str) -> str:
    if value not in allowed:
        raise ValueError(f'Unknown {what}.')
    return value


# ── Who can be assigned ─────────────────────────────────────────────────────

def can_be_assigned(db: Session, user: User | None) -> bool:
    from backend.app.dependencies.roles import role_permissions
    from backend.app.services.departments import department_of
    return bool(user and user.is_verified and not user.suspended_at and department_of(user) == 'legal'
                and 'matters:read' in role_permissions(db, user.role))


def assignees(db: Session) -> list[User]:
    people = (db.query(User).filter(User.role.isnot(None), User.is_verified.is_(True), User.suspended_at.is_(None))
              .order_by(User.full_name, User.id).all())
    return [u for u in people if can_be_assigned(db, u)]


def _assignee(db: Session, assignee_id: int | None) -> int | None:
    if assignee_id is None:
        return None
    person = db.get(User, assignee_id)
    if not can_be_assigned(db, person):
        raise ValueError('Matters can only be assigned to people in the Legal department.')
    return person.id


def _name(db: Session, user_id: int | None) -> str | None:
    if not user_id:
        return None
    person = db.get(User, user_id)
    return (person.full_name or 'Team member') if person else None


# ── Matters ─────────────────────────────────────────────────────────────────

def create(db: Session, user: User, kind: str, title: str, counterparty: str | None = None,
           priority: str = 'normal', due_on: date | None = None, assignee_id: int | None = None,
           note: str | None = None) -> LegalMatter:
    matter = LegalMatter(kind=_check(kind, KINDS, 'matter type'), title=_require(title, 200, 'A title'),
                         counterparty=_clean(counterparty, 200), priority=_check(priority, PRIORITIES, 'priority'),
                         status='open', due_on=due_on, assignee_id=_assignee(db, assignee_id), created_by=user.id)
    db.add(matter)
    db.flush()
    _event(db, matter, 'opened', user.id, _clean(note, 4000))
    if matter.assignee_id:
        _event(db, matter, 'assigned', user.id, f'Assigned to {_name(db, matter.assignee_id)}.')
    db.commit()
    return matter


def _open(matter: LegalMatter):
    if matter.status == 'closed':
        raise WorkflowError('This matter is closed. Reopen it first.')


def update(db: Session, user: User, matter: LegalMatter, changes: dict) -> list[str]:
    """Apply status / priority / assignee / due date / title / other side. Returns what changed."""
    _open(matter)
    done: list[str] = []
    if 'status' in changes and changes['status'] != matter.status:
        new = changes['status']
        if new not in OPEN_STATUSES:
            raise ValueError('Use "Close matter" to close it.')
        done.append(f'Status: {STATUSES[matter.status]} → {STATUSES[new]}')
        matter.status = new
    if 'priority' in changes and changes['priority'] != matter.priority:
        new = _check(changes['priority'], PRIORITIES, 'priority')
        done.append(f'Priority: {PRIORITIES[matter.priority]} → {PRIORITIES[new]}')
        matter.priority = new
    if 'assignee_id' in changes and changes['assignee_id'] != matter.assignee_id:
        matter.assignee_id = _assignee(db, changes['assignee_id'])
        done.append(f'Assigned to {_name(db, matter.assignee_id)}' if matter.assignee_id else 'Unassigned')
    if 'due_on' in changes and changes['due_on'] != matter.due_on:
        matter.due_on = changes['due_on']
        done.append(f'Due date: {matter.due_on.isoformat()}' if matter.due_on else 'Due date removed')
    if 'title' in changes:
        title = _require(changes['title'], 200, 'A title')
        if title != matter.title:
            matter.title = title
            done.append('Title changed')
    if 'counterparty' in changes:
        other = _clean(changes['counterparty'], 200)
        if other != matter.counterparty:
            matter.counterparty = other
            done.append('Other side changed')
    if done:
        _event(db, matter, 'updated', user.id, '; '.join(done) + '.')
        matter.updated_at = datetime.utcnow()
        db.commit()
    return done


def add_note(db: Session, user: User, matter: LegalMatter, note: str) -> None:
    _event(db, matter, 'note', user.id, _require(note, 4000, 'A note'))
    matter.updated_at = datetime.utcnow()
    db.commit()


def close(db: Session, user: User, matter: LegalMatter, outcome: str) -> None:
    _open(matter)
    matter.outcome_note = _require(outcome, 2000, 'An outcome note')
    matter.status, matter.closed_at = 'closed', datetime.utcnow()
    _event(db, matter, 'closed', user.id, matter.outcome_note)
    db.commit()


def reopen(db: Session, user: User, matter: LegalMatter, reason: str) -> None:
    if matter.status != 'closed':
        raise WorkflowError('This matter is not closed.')
    matter.status, matter.closed_at = 'in_progress', None
    _event(db, matter, 'reopened', user.id, _require(reason, 1000, 'A reason'))
    db.commit()


def set_hold(db: Session, user: User, matter: LegalMatter, on: bool, reason: str) -> None:
    if bool(matter.legal_hold) == on:
        raise WorkflowError('A legal hold is already in place.' if on else 'There is no legal hold to lift.')
    matter.legal_hold = on
    _event(db, matter, 'hold_placed' if on else 'hold_lifted', user.id, _require(reason, 1000, 'A reason'))
    db.commit()


LIFECYCLE = ('opened', 'closed', 'reopened', 'hold_placed', 'hold_lifted', 'file_downloaded')


def lifecycle(db: Session, matter: LegalMatter) -> dict:
    """What the monthly summary needs to keep counting a matter after it is deleted:
    its type, when it was opened and when each status event happened. Action names
    and times only: no title, other side, notes, people or file names."""
    rows = (db.query(LegalMatterEvent.action, LegalMatterEvent.at)
            .filter(LegalMatterEvent.matter_id == matter.id, LegalMatterEvent.action.in_(LIFECYCLE))
            .order_by(LegalMatterEvent.at, LegalMatterEvent.id).all())
    return {'opened_at': matter.created_at.isoformat(), 'kind': matter.kind,
            'events': [[action, at.isoformat()] for action, at in rows]}


def delete(db: Session, matter: LegalMatter) -> int:
    """Delete a closed matter without a hold, its history and its files. Returns the file count."""
    if matter.status != 'closed':
        raise WorkflowError('Only closed matters can be deleted.')
    if matter.legal_hold:
        raise WorkflowError('This matter is under a legal hold and cannot be deleted.')
    keys = [k for (k,) in db.query(LegalMatterFile.storage_key).filter(LegalMatterFile.matter_id == matter.id)]
    count = db.query(LegalMatterFile).filter(LegalMatterFile.matter_id == matter.id).count()
    db.query(LegalMatterFile).filter(LegalMatterFile.matter_id == matter.id).delete(synchronize_session=False)
    db.query(LegalMatterEvent).filter(LegalMatterEvent.matter_id == matter.id).delete(synchronize_session=False)
    db.delete(matter)
    db.commit()
    for key in keys:
        storage.delete_object(key)
    return count


# ── Files ───────────────────────────────────────────────────────────────────

def detect_type(raw: bytes) -> str | None:
    if raw.startswith(b'%PDF-'):
        return 'pdf'
    if raw.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'png'
    if raw.startswith(b'\xff\xd8\xff'):
        return 'jpg'
    if raw.startswith(b'PK\x03\x04'):
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                if 'word/document.xml' in archive.namelist():
                    return 'docx'
        except zipfile.BadZipFile:
            return None
    return None


def safe_filename(name: str | None, kind: str) -> str:
    base = os.path.basename((name or '').replace('\\', '/'))
    base = re.sub(r'[^\w.\- ()]+', '_', base).strip(' ._') or 'file'
    stem, ext = os.path.splitext(base)
    return f'{stem[:150]}{FILE_TYPES[kind][1]}'


def add_file(db: Session, user: User, matter: LegalMatter, filename: str | None, raw: bytes) -> LegalMatterFile:
    _open(matter)
    if not raw:
        raise ValueError('The file is empty.')
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError('Files can be up to 10 MB.')
    kind = detect_type(raw)
    if not kind:
        raise ValueError('Only PDF, DOCX, PNG and JPG files can be attached.')
    if db.query(LegalMatterFile).filter(LegalMatterFile.matter_id == matter.id).count() >= MAX_FILES_PER_MATTER:
        raise ValueError(f'A matter can hold up to {MAX_FILES_PER_MATTER} files.')
    digest = hashlib.sha256(raw).hexdigest()
    record = LegalMatterFile(matter_id=matter.id, filename=safe_filename(filename, kind),
                             content_type=FILE_TYPES[kind][0], size_bytes=len(raw), sha256=digest,
                             uploaded_by=user.id)
    key = None
    if storage.s3_enabled():
        key = f'legal/matters/{matter.id}/{uuid.uuid4().hex}{FILE_TYPES[kind][1]}'
        extra = {'ServerSideEncryption': 'aws:kms'}
        if os.getenv('RESUME_S3_KMS_KEY_ID'):
            extra['SSEKMSKeyId'] = os.getenv('RESUME_S3_KMS_KEY_ID')
        storage.client().put_object(Bucket=storage._bucket(), Key=key, Body=raw, ContentType=record.content_type,
                                    ChecksumAlgorithm='SHA256', Metadata={'sha256': digest}, **extra)
        record.storage_key = key
    else:
        record.content = raw
    try:
        db.add(record)
        db.flush()
        _event(db, matter, 'file_added', user.id, record.filename)
        matter.updated_at = datetime.utcnow()
        db.commit()
    except Exception:
        db.rollback()
        storage.delete_object(key)
        raise
    return record


def read_file(db: Session, user: User, matter: LegalMatter, record: LegalMatterFile) -> bytes:
    if record.storage_key:
        body = storage.client().get_object(Bucket=storage._bucket(), Key=record.storage_key)['Body'].read()
    else:
        body = record.content or b''
    if hashlib.sha256(body).hexdigest() != record.sha256:
        logger.error('legal_file_integrity_mismatch file_id=%s', record.id)
        raise storage.StorageIntegrityError('This file failed its integrity check.')
    record.download_count = (record.download_count or 0) + 1
    _event(db, matter, 'file_downloaded', user.id, record.filename)
    db.commit()
    return body


# ── Views ───────────────────────────────────────────────────────────────────

def _names(db: Session, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    return {u.id: (u.full_name or 'Team member') for u in db.query(User).filter(User.id.in_(ids))} if ids else {}


def view(matter: LegalMatter, names: dict[int, str], today: date) -> dict:
    days_left = (matter.due_on - today).days if matter.due_on and matter.status != 'closed' else None
    return {
        'id': matter.id, 'ref': ref(matter), 'kind': matter.kind, 'kind_label': KINDS.get(matter.kind, matter.kind),
        'title': matter.title, 'counterparty': matter.counterparty,
        'priority': matter.priority, 'priority_label': PRIORITIES.get(matter.priority, matter.priority),
        'status': matter.status, 'status_label': STATUSES.get(matter.status, matter.status),
        'assignee_id': matter.assignee_id, 'assignee': names.get(matter.assignee_id),
        'due_on': matter.due_on.isoformat() if matter.due_on else None, 'days_left': days_left,
        'legal_hold': bool(matter.legal_hold), 'outcome_note': matter.outcome_note,
        'closed_at': matter.closed_at.isoformat() if matter.closed_at else None,
        'created_at': matter.created_at.isoformat() if matter.created_at else None,
        'created_by': names.get(matter.created_by),
    }


def list_matters(db: Session, today: date | None = None) -> dict:
    today = today or date.today()
    matters = db.query(LegalMatter).order_by(LegalMatter.id.desc()).all()
    names = _names(db, [m.assignee_id for m in matters] + [m.created_by for m in matters])
    open_ = [m for m in matters if m.status != 'closed']
    since = datetime.utcnow() - timedelta(days=90)
    summary = {
        'open': len(open_),
        'urgent_or_high': sum(1 for m in open_ if m.priority in ('urgent', 'high')),
        'due_7_days': sum(1 for m in open_ if m.due_on and today <= m.due_on <= today + timedelta(days=7)),
        'overdue': sum(1 for m in open_ if m.due_on and m.due_on < today),
        'waiting': sum(1 for m in open_ if m.status == 'waiting'),
        'closed_90_days': sum(1 for m in matters if m.status == 'closed' and m.closed_at and m.closed_at >= since),
    }
    return {'items': [view(m, names, today) for m in matters], 'summary': summary,
            'assignees': [{'id': u.id, 'name': u.full_name or 'Team member'} for u in assignees(db)],
            'kinds': KINDS, 'priorities': PRIORITIES, 'statuses': STATUSES}


def detail(db: Session, matter: LegalMatter) -> dict:
    files = (db.query(LegalMatterFile).filter(LegalMatterFile.matter_id == matter.id)
             .order_by(LegalMatterFile.id).all())
    events = (db.query(LegalMatterEvent).filter(LegalMatterEvent.matter_id == matter.id)
              .order_by(LegalMatterEvent.at, LegalMatterEvent.id).all())
    names = _names(db, [matter.assignee_id, matter.created_by] + [f.uploaded_by for f in files]
                   + [e.user_id for e in events])
    return {
        **view(matter, names, date.today()),
        'files': [{'id': f.id, 'filename': f.filename, 'content_type': f.content_type, 'size_bytes': f.size_bytes,
                   'uploaded_by': names.get(f.uploaded_by), 'uploaded_at': f.uploaded_at.isoformat(),
                   'download_count': f.download_count or 0} for f in files],
        'events': [{'at': e.at.isoformat(), 'action': e.action, 'by': names.get(e.user_id), 'note': e.note}
                   for e in events],
    }
