"""Public legal pages, member change notices, and the Legal console.

Console permissions: ``legal:read`` to open it, ``legal:manage`` to edit and submit,
``legal:approve`` to approve or send back, and ``legal:publish`` (any document) or
``legal:publish_privacy`` (privacy documents) to publish an approved version.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import get_current_user
from backend.app.dependencies.roles import require_console, role_permissions
from backend.app.services import legal_docs
from backend.app.services.audit import record_event

router = APIRouter(tags=["Legal"])
console_router = APIRouter(tags=["Legal console"])


def _slug(slug: str) -> str:
    if slug not in legal_docs.DOCS:
        raise HTTPException(404, 'Unknown document.')
    return slug


def _trace(request: Request):
    return getattr(request.state, 'trace_id', None)


# ── Public ──────────────────────────────────────────────────────────────────

@router.get('')
def list_documents(db: Session = Depends(get_db)):
    views = (legal_docs.public_view(db, slug) for slug in legal_docs.DOCS)
    return [{k: v for k, v in view.items() if k != 'body'} for view in views if view]


@router.get('/notices/current')
def my_notices(db: Session = Depends(get_db), user=Depends(get_current_user)):
    """Material changes to documents this member should know about (banner)."""
    return {'notices': legal_docs.notices_for(db, user)}


@router.post('/notices/{version_id}/dismiss')
def dismiss_notice(version_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    if not legal_docs.dismiss(db, user.id, version_id):
        raise HTTPException(404, 'Notice not found.')
    db.commit()
    return {'notices': legal_docs.notices_for(db, user)}


@router.get('/{slug}')
def read_document(slug: str, db: Session = Depends(get_db)):
    view = legal_docs.public_view(db, _slug(slug))
    if view is None:
        raise HTTPException(404, 'This document has not been published yet.')
    return view


# ── Console ─────────────────────────────────────────────────────────────────

class DraftIn(BaseModel):
    title: str
    body: str


class RejectIn(BaseModel):
    note: str = Field('', max_length=500)


class PublishIn(BaseModel):
    note: str = Field('', max_length=255)
    material: bool = False
    effective_at: datetime | None = None
    scheduled_for: datetime | None = None


def _naive(value: datetime | None) -> datetime | None:
    """Store UTC without tzinfo, like the rest of the schema."""
    if value is None or value.tzinfo is None:
        return value
    return (value - value.utcoffset()).replace(tzinfo=None)


def _view(db, slug, user):
    return legal_docs.console_view(db, slug, user, role_permissions(db, user.role))


def _act(db, request, user, slug, action, fn, *, details=None):
    try:
        row = fn()
    except legal_docs.WorkflowError as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    record_event(f'legal.{action}', actor=user, trace_id=_trace(request),
                 details={'document': slug, **(details(row) if details else {})})
    return _view(db, slug, user)


@console_router.get('')
def console_list(db: Session = Depends(get_db), user=Depends(require_console('legal:read'))):
    permissions = role_permissions(db, user.role)
    return [legal_docs.console_view(db, slug, user, permissions) for slug in legal_docs.DOCS]


@console_router.put('/{slug}')
def console_save(slug: str, body: DraftIn, request: Request, db: Session = Depends(get_db),
                 user=Depends(require_console('legal:manage'))):
    slug = _slug(slug)
    try:
        legal_docs.save_draft(db, slug, body.title, body.body, user.id)
    except legal_docs.WorkflowError as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    record_event('legal.draft_saved', actor=user, trace_id=_trace(request), details={'document': slug})
    return _view(db, slug, user)


@console_router.post('/{slug}/submit')
def console_submit(slug: str, request: Request, db: Session = Depends(get_db),
                   user=Depends(require_console('legal:manage'))):
    slug = _slug(slug)
    return _act(db, request, user, slug, 'submitted', lambda: legal_docs.submit(db, slug, user.id))


@console_router.post('/{slug}/withdraw')
def console_withdraw(slug: str, request: Request, db: Session = Depends(get_db),
                     user=Depends(require_console('legal:manage'))):
    slug = _slug(slug)
    return _act(db, request, user, slug, 'withdrawn', lambda: legal_docs.withdraw(db, slug, user.id))


@console_router.post('/{slug}/approve')
def console_approve(slug: str, request: Request, db: Session = Depends(get_db),
                    user=Depends(require_console('legal:approve'))):
    slug = _slug(slug)
    return _act(db, request, user, slug, 'approved', lambda: legal_docs.approve(db, slug, user.id))


@console_router.post('/{slug}/reject')
def console_reject(slug: str, body: RejectIn, request: Request, db: Session = Depends(get_db),
                   user=Depends(require_console('legal:approve'))):
    slug = _slug(slug)
    return _act(db, request, user, slug, 'sent_back', lambda: legal_docs.reject(db, slug, user.id, body.note))


def _require_publisher(db, user, slug):
    if not legal_docs.can_publish(slug, role_permissions(db, user.role)):
        raise HTTPException(403, 'Only General Counsel can publish this document.'
                            if slug not in legal_docs.PRIVACY_DOCS
                            else 'Only General Counsel or the Privacy Officer can publish this document.')


@console_router.post('/{slug}/publish')
def console_publish(slug: str, body: PublishIn, request: Request, db: Session = Depends(get_db),
                    user=Depends(require_console('legal:read'))):
    from backend.app.services import security_events
    slug = _slug(slug)
    _require_publisher(db, user, slug)
    result = {}

    def run():
        row, went_live = legal_docs.publish(db, slug, user.id, body.note, body.material,
                                            _naive(body.effective_at), _naive(body.scheduled_for))
        result.update(row=row, live=went_live)
        return row

    view = _act(db, request, user, slug, 'published', run,
                details=lambda row: {'version': row.version, 'scheduled_for': row.scheduled_for,
                                     'material': bool(row.material)})
    if result.get('live'):
        security_events.record('legal.published', request, user=user,
                               details={'document': slug, 'version': result['row'].version})
    return view


@console_router.post('/{slug}/cancel-schedule')
def console_cancel_schedule(slug: str, request: Request, db: Session = Depends(get_db),
                            user=Depends(require_console('legal:read'))):
    slug = _slug(slug)
    _require_publisher(db, user, slug)
    return _act(db, request, user, slug, 'schedule_cancelled', lambda: legal_docs.cancel_schedule(db, slug))
