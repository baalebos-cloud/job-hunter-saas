"""Legal console: privacy request queue (see services/privacy_requests.py).

Everything here needs ``privacy:manage``. Requesters appear with a masked email
only; every action is written to the audit log without personal data.
"""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.roles import require_console
from backend.app.models.privacy_request import PrivacyRequest
from backend.app.services import privacy_requests as svc
from backend.app.services.audit import record_event

router = APIRouter(tags=['Privacy console'])
manage = require_console('privacy:manage')


class StaffRequestIn(BaseModel):
    email: str = Field(..., max_length=254)
    kind: str = Field(..., max_length=20)
    details: str | None = Field(None, max_length=4000)
    received_on: date | None = None


class AssignIn(BaseModel):
    owner_id: int


class ReasonIn(BaseModel):
    reason: str = Field(..., max_length=1000)


class NoteIn(BaseModel):
    note: str | None = Field(None, max_length=1000)


def _run(fn):
    try:
        return fn()
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    except svc.WorkflowError as exc:
        raise HTTPException(409, str(exc))
    except ValueError as exc:
        raise HTTPException(422, str(exc))


def _audit(request: Request, user, action: str, req: PrivacyRequest, **extra):
    record_event(f'privacy.request_{action}', actor=user, trace_id=getattr(request.state, 'trace_id', None),
                 details={'ref': svc.ref(req), 'kind': req.kind, **extra})


def _one(db: Session, req: PrivacyRequest) -> dict:
    names = svc._names(db, [req.owner_id])
    return svc.view(db, req, names, date.today())


@router.get('/requests')
def queue(db: Session = Depends(get_db), user=Depends(manage)):
    return svc.list_requests(db)


@router.post('/requests', status_code=201)
def log_request(body: StaffRequestIn, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    req = _run(lambda: svc.create_by_staff(db, user, body.email, body.kind, body.details, body.received_on))
    _audit(request, user, 'logged', req)
    return _one(db, req)


@router.get('/requests/{request_id}/timeline')
def request_timeline(request_id: int, db: Session = Depends(get_db), user=Depends(manage)):
    if not db.get(PrivacyRequest, request_id):
        raise HTTPException(404, 'Request not found.')
    return {'events': svc.timeline(db, request_id)}


@router.post('/requests/{request_id}/assign')
def assign(request_id: int, body: AssignIn, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    req = _run(lambda: svc.assign(db, request_id, body.owner_id, user))
    _audit(request, user, 'assigned', req)
    return _one(db, req)


@router.post('/requests/{request_id}/extend')
def extend(request_id: int, body: ReasonIn, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    req = _run(lambda: svc.extend(db, request_id, body.reason, user))
    _audit(request, user, 'extended', req, due_on=req.due_on.isoformat())
    return _one(db, req)


@router.post('/requests/{request_id}/refuse')
def refuse(request_id: int, body: ReasonIn, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    req = _run(lambda: svc.refuse(db, request_id, body.reason, user))
    _audit(request, user, 'refused', req)
    return _one(db, req)


@router.post('/requests/{request_id}/complete')
def complete(request_id: int, body: NoteIn, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    req = _run(lambda: svc.complete(db, request_id, body.note, user, request))
    _audit(request, user, 'completed', req)
    return _one(db, req)
