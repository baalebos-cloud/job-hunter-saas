"""Team console: Marketing > Partnerships (see services/partnerships.py).

Reading needs ``partners:read`` and never returns the contact person's details,
notes or history. Adding, editing, moving and notes need ``partners:manage``.
Making a partnership active also needs ``marketing:approve`` (Head of
Marketing) and a closed Legal matter. Audit entries carry ids, stages and field
names only.
"""
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.database import get_db
from backend.app.dependencies.roles import has_permission, require_console
from backend.app.models.partner import Partner
from backend.app.services import partnerships as svc
from backend.app.services.audit import record_event
from backend.app.services.marketing import WorkflowError

router = APIRouter(tags=['Partnerships'])
read = require_console('partners:read')
manage = require_console('partners:manage')


class PartnerIn(BaseModel):
    name: str = Field(..., max_length=160)
    kind: str = Field(..., max_length=20)
    summary: str | None = Field(None, max_length=1000)
    owner_id: int | None = None
    next_follow_up: date | None = None
    campaign_id: int | None = None
    contact_name: str | None = Field(None, max_length=120)
    contact_email: str | None = Field(None, max_length=254)
    contact_phone: str | None = Field(None, max_length=40)


class PartnerPatch(BaseModel):
    name: str | None = Field(None, max_length=160)
    kind: str | None = Field(None, max_length=20)
    summary: str | None = Field(None, max_length=1000)
    owner_id: int | None = None
    next_follow_up: date | None = None
    campaign_id: int | None = None
    contact_name: str | None = Field(None, max_length=120)
    contact_email: str | None = Field(None, max_length=254)
    contact_phone: str | None = Field(None, max_length=40)


class MoveIn(BaseModel):
    stage: str = Field(..., max_length=12)
    note: str | None = Field(None, max_length=1000)


class NoteIn(BaseModel):
    note: str = Field(..., max_length=4000)


def _run(fn, db: Session):
    try:
        return fn()
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(403, str(exc)) from exc
    except (LookupError, ValueError, WorkflowError) as exc:
        db.rollback()                        # never leave a half-made change in the session
        code = 404 if isinstance(exc, LookupError) else 409 if isinstance(exc, WorkflowError) else 422
        raise HTTPException(code, str(exc)) from exc


def _get(db: Session, partner_id: int) -> Partner:
    partner = db.get(Partner, partner_id)
    if not partner:
        raise HTTPException(404, 'Partner not found.')
    return partner


def _audit(request: Request, user, action: str, **details):
    record_event(f'partners.{action}', actor=user, trace_id=getattr(request.state, 'trace_id', None), details=details)


def _today() -> date:
    return datetime.utcnow().date()


def _payload(db: Session, request: Request, user) -> dict:
    can_manage = has_permission(db, user, 'partners:manage')
    data = svc.overview(db, settings.API_PUBLIC_URL or str(request.base_url), _today(), with_people=can_manage)
    return {**data, 'owners': svc.owners(db) if can_manage else [], 'can_manage': can_manage,
            'can_approve': has_permission(db, user, 'marketing:approve')}


@router.get('')
def overview(request: Request, db: Session = Depends(get_db), user=Depends(read)):
    return _payload(db, request, user)


@router.post('', status_code=201)
def add_partner(body: PartnerIn, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    partner = _run(lambda: svc.create_partner(db, user, **body.model_dump()), db)
    _audit(request, user, 'added', partner_id=partner.id, kind=partner.kind)
    return _payload(db, request, user)


@router.patch('/{partner_id}')
def edit_partner(partner_id: int, body: PartnerPatch, request: Request, db: Session = Depends(get_db),
                 user=Depends(manage)):
    partner = _get(db, partner_id)
    changed = _run(lambda: svc.update_partner(db, user, partner, **body.model_dump(exclude_unset=True)), db)
    if changed:
        _audit(request, user, 'updated', partner_id=partner.id, fields=changed)
    return _payload(db, request, user)


@router.post('/{partner_id}/stage')
def move_partner(partner_id: int, body: MoveIn, request: Request, db: Session = Depends(get_db),
                 user=Depends(manage)):
    partner = _get(db, partner_id)
    before = partner.stage
    opened = _run(lambda: svc.move(db, user, partner, body.stage, body.note,
                                   can_approve=has_permission(db, user, 'marketing:approve')), db)
    _audit(request, user, 'stage', partner_id=partner.id, stage_from=before, stage_to=partner.stage,
           legal_matter_id=opened.id if opened else None)
    return _payload(db, request, user)


@router.post('/{partner_id}/notes')
def add_note(partner_id: int, body: NoteIn, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    partner = _get(db, partner_id)
    _run(lambda: svc.add_note(db, user, partner, body.note), db)
    _audit(request, user, 'note_added', partner_id=partner.id)
    return _payload(db, request, user)
