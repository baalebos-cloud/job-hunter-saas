"""Legal console: compliance register and feature sign-offs (see services/compliance.py).

``compliance:read`` opens both tabs, ``compliance:manage`` edits the register and
``features:signoff`` approves, rejects or withdraws a feature's legal sign-off.
"""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.roles import require_console, role_permissions
from backend.app.services import compliance
from backend.app.services.audit import record_event

router = APIRouter(tags=['Compliance console'])


class EvidenceIn(BaseModel):
    label: str = Field('', max_length=120)
    url: str = Field(..., max_length=1000)


class ItemIn(BaseModel):
    title: str | None = Field(None, max_length=200)
    source: str | None = Field(None, max_length=300)
    owner_id: int | None = None
    status: str | None = None
    review_date: date | None = None
    features: list[str] | None = Field(None, max_length=len(compliance.FEATURES))
    notes: str | None = Field(None, max_length=10000)
    evidence: list[EvidenceIn] | None = Field(None, max_length=compliance.MAX_EVIDENCE)


class DecisionIn(BaseModel):
    note: str | None = Field(None, max_length=1000)
    item_ids: list[int] = Field(default_factory=list, max_length=50)


def _trace(request: Request):
    return getattr(request.state, 'trace_id', None)


def _data(body: ItemIn) -> dict:
    data = body.model_dump(exclude_unset=True)
    if 'evidence' in data and data['evidence'] is not None:
        data['evidence'] = [dict(e) for e in data['evidence']]
    return data


def _register(db: Session, user) -> dict:
    permissions = role_permissions(db, user.role)
    return {'items': compliance.list_items(db), 'owners': compliance.owners(db),
            'statuses': compliance.STATUSES, 'features': compliance.FEATURES,
            'can_manage': 'compliance:manage' in permissions}


@router.get('/register')
def register(db: Session = Depends(get_db), user=Depends(require_console('compliance:read'))):
    return _register(db, user)


@router.post('/register', status_code=201)
def create_item(body: ItemIn, request: Request, db: Session = Depends(get_db),
                user=Depends(require_console('compliance:manage'))):
    try:
        item = compliance.create(db, _data(body), user.id)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    record_event('compliance.item_created', actor=user, trace_id=_trace(request),
                 details={'item_id': item.id, 'status': item.status})
    return _register(db, user)


@router.put('/register/{item_id}')
def update_item(item_id: int, body: ItemIn, request: Request, db: Session = Depends(get_db),
                user=Depends(require_console('compliance:manage'))):
    try:
        item = compliance.update(db, item_id, _data(body), user.id)
    except LookupError as exc:
        db.rollback()
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    record_event('compliance.item_updated', actor=user, trace_id=_trace(request),
                 details={'item_id': item.id, 'status': item.status})
    return _register(db, user)


@router.post('/register/suggested')
def add_suggested(request: Request, db: Session = Depends(get_db),
                  user=Depends(require_console('compliance:manage'))):
    added = compliance.add_suggested(db, user.id)
    db.commit()
    record_event('compliance.suggested_added', actor=user, trace_id=_trace(request), details={'added': added})
    return {**_register(db, user), 'added': added}


@router.get('/register/{item_id}/history')
def item_history(item_id: int, db: Session = Depends(get_db), user=Depends(require_console('compliance:read'))):
    return compliance.history(db, item_id)


def _signoffs(db: Session, user) -> dict:
    permissions = role_permissions(db, user.role)
    return {'features': [compliance.signoff_view(db, f) for f in compliance.GATED],
            'items': [{'id': i['id'], 'title': i['title'], 'status_label': i['status_label']}
                      for i in compliance.list_items(db)],
            'can_decide': 'features:signoff' in permissions}


@router.get('/signoffs')
def signoffs(db: Session = Depends(get_db), user=Depends(require_console('compliance:read'))):
    return _signoffs(db, user)


@router.post('/signoffs/{feature}/{action}')
def decide(feature: str, action: str, body: DecisionIn, request: Request, db: Session = Depends(get_db),
           user=Depends(require_console('features:signoff'))):
    decision = {'approve': 'approved', 'reject': 'rejected', 'withdraw': 'withdrawn'}.get(action)
    if not decision:
        raise HTTPException(404, 'Unknown action.')
    try:
        row = compliance.decide(db, feature, decision, user.id, body.note, body.item_ids)
    except LookupError as exc:
        db.rollback()
        raise HTTPException(404, str(exc)) from exc
    except compliance.WorkflowError as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    record_event(f'feature_signoff.{decision}', actor=user, trace_id=_trace(request),
                 details={'feature': feature, 'signoff_id': row.id, 'items': row.item_ids})
    if decision == 'withdrawn':
        compliance.notify_withdrawal(db, feature, row.note or '')
    return _signoffs(db, user)
