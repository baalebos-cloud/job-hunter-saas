"""Team console: Marketing > Community (see services/community.py).

Reading needs ``community:read``; changes need ``community:manage``; approving
guidelines needs ``marketing:approve``; the relationship log (names of
moderators and key members) needs ``community:contacts``. Every change is
written to the audit log with ids and field names only, never names or notes.
"""
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.database import get_db
from backend.app.dependencies.roles import has_permission, require_console
from backend.app.models.community import Community, CommunityActivity, CommunityContact
from backend.app.services import community as svc
from backend.app.services.audit import record_event
from backend.app.services.marketing import WorkflowError

router = APIRouter(tags=['Community'])
read = require_console('community:read')
manage = require_console('community:manage')
approve = require_console('marketing:approve')
contacts_perm = require_console('community:contacts')


class CommunityIn(BaseModel):
    name: str = Field(..., max_length=160)
    platform: str = Field(..., max_length=20)
    join_url: str | None = Field(None, max_length=500)
    description: str | None = Field(None, max_length=1000)
    owner_id: int | None = None


class CommunityPatch(BaseModel):
    name: str | None = Field(None, max_length=160)
    platform: str | None = Field(None, max_length=20)
    join_url: str | None = Field(None, max_length=500)
    description: str | None = Field(None, max_length=1000)
    owner_id: int | None = None
    status: str | None = Field(None, max_length=10)


class MembersIn(BaseModel):
    members: int
    as_of: date


class ActivityIn(BaseModel):
    kind: str = Field(..., max_length=16)
    title: str = Field(..., max_length=200)
    host: str | None = Field(None, max_length=120)
    starts_on: date
    ends_on: date | None = None
    community_id: int | None = None


class ActivityPatch(BaseModel):
    kind: str | None = Field(None, max_length=16)
    title: str | None = Field(None, max_length=200)
    host: str | None = Field(None, max_length=120)
    starts_on: date | None = None
    ends_on: date | None = None


class DoneIn(BaseModel):
    attendance: int | None = None


class GuidelineIn(BaseModel):
    body: str = Field(..., max_length=20000)
    change_note: str | None = Field(None, max_length=500)


class ContactIn(BaseModel):
    name: str | None = Field(None, max_length=120)
    relation: str | None = Field(None, max_length=16)
    community_id: int | None = None
    notes: str | None = Field(None, max_length=2000)
    last_contacted_on: date | None = None


def _run(fn):
    try:
        return fn()
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    except WorkflowError as exc:
        raise HTTPException(409, str(exc))
    except ValueError as exc:
        raise HTTPException(422, str(exc))


def _get(db: Session, model, item_id: int, what: str):
    item = db.get(model, item_id)
    if not item:
        raise HTTPException(404, f'{what} not found.')
    return item


def _audit(request: Request, user, action: str, **details):
    record_event(f'community.{action}', actor=user, trace_id=getattr(request.state, 'trace_id', None), details=details)


def _today() -> date:
    return datetime.utcnow().date()


def _payload(db: Session, request: Request, user) -> dict:
    return {**svc.overview(db, settings.API_PUBLIC_URL or str(request.base_url), _today()),
            'can_manage': has_permission(db, user, 'community:manage'),
            'can_approve': has_permission(db, user, 'marketing:approve'),
            'can_see_contacts': has_permission(db, user, 'community:contacts')}


@router.get('')
def overview(request: Request, db: Session = Depends(get_db), user=Depends(read)):
    return _payload(db, request, user)


# ── Communities ──────────────────────────────────────────────────────────────

@router.post('/communities', status_code=201)
def add_community(body: CommunityIn, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    c = _run(lambda: svc.create_community(db, user, body.name, body.platform, body.join_url, body.description,
                                          body.owner_id))
    _audit(request, user, 'community_added', community_id=c.id, code=c.code, platform=c.platform)
    return _payload(db, request, user)


@router.patch('/communities/{community_id}')
def edit_community(community_id: int, body: CommunityPatch, request: Request, db: Session = Depends(get_db),
                   user=Depends(manage)):
    c = _get(db, Community, community_id, 'Community')
    changed = _run(lambda: svc.update_community(db, c, **body.model_dump(exclude_unset=True)))
    if changed:
        _audit(request, user, 'community_updated', community_id=c.id, fields=changed)
    return _payload(db, request, user)


@router.post('/communities/{community_id}/members')
def record_members(community_id: int, body: MembersIn, request: Request, db: Session = Depends(get_db),
                   user=Depends(manage)):
    c = _get(db, Community, community_id, 'Community')
    _run(lambda: svc.record_members(db, user, c, body.members, body.as_of, _today()))
    _audit(request, user, 'members_recorded', community_id=c.id, members=body.members, as_of=body.as_of.isoformat())
    return _payload(db, request, user)


# ── Activities ───────────────────────────────────────────────────────────────

@router.post('/activities', status_code=201)
def add_activity(body: ActivityIn, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    a = _run(lambda: svc.create_activity(db, user, body.kind, body.title, body.starts_on, body.ends_on, body.host,
                                         body.community_id))
    _audit(request, user, 'activity_added', activity_id=a.id, code=a.code, kind=a.kind)
    return _payload(db, request, user)


@router.patch('/activities/{activity_id}')
def edit_activity(activity_id: int, body: ActivityPatch, request: Request, db: Session = Depends(get_db),
                  user=Depends(manage)):
    a = _get(db, CommunityActivity, activity_id, 'Activity')
    changed = _run(lambda: svc.update_activity(db, a, **body.model_dump(exclude_unset=True)))
    if changed:
        _audit(request, user, 'activity_updated', activity_id=a.id, fields=changed)
    return _payload(db, request, user)


@router.post('/activities/{activity_id}/done')
def activity_done(activity_id: int, body: DoneIn, request: Request, db: Session = Depends(get_db),
                  user=Depends(manage)):
    a = _get(db, CommunityActivity, activity_id, 'Activity')
    _run(lambda: svc.complete_activity(db, a, body.attendance, _today()))
    _audit(request, user, 'activity_done', activity_id=a.id, attendance=body.attendance)
    return _payload(db, request, user)


@router.post('/activities/{activity_id}/cancel')
def activity_cancel(activity_id: int, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    a = _get(db, CommunityActivity, activity_id, 'Activity')
    _run(lambda: svc.cancel_activity(db, a))
    _audit(request, user, 'activity_cancelled', activity_id=a.id)
    return _payload(db, request, user)


# ── Guidelines ───────────────────────────────────────────────────────────────

@router.put('/guidelines/draft')
def save_guidelines(body: GuidelineIn, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    g = _run(lambda: svc.save_draft(db, user, body.body, body.change_note))
    _audit(request, user, 'guidelines_draft_saved', version=g.version)
    return _payload(db, request, user)


@router.post('/guidelines/approve')
def approve_guidelines(request: Request, db: Session = Depends(get_db), user=Depends(approve)):
    g = _run(lambda: svc.approve_draft(db, user))
    _audit(request, user, 'guidelines_approved', version=g.version)
    return _payload(db, request, user)


@router.delete('/guidelines/draft')
def discard_guidelines(request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    version = _run(lambda: svc.discard_draft(db))
    _audit(request, user, 'guidelines_draft_discarded', version=version)
    return _payload(db, request, user)


# ── Relationship log (personal data) ─────────────────────────────────────────

@router.get('/contacts')
def list_contacts(db: Session = Depends(get_db), user=Depends(contacts_perm)):
    return {'contacts': svc.contacts(db)}


@router.post('/contacts', status_code=201)
def add_contact(body: ContactIn, request: Request, db: Session = Depends(get_db), user=Depends(contacts_perm)):
    c = _run(lambda: svc.save_contact(db, user, None, **body.model_dump(exclude_unset=True)))
    _audit(request, user, 'contact_added', contact_id=c.id)
    return {'contacts': svc.contacts(db)}


@router.patch('/contacts/{contact_id}')
def edit_contact(contact_id: int, body: ContactIn, request: Request, db: Session = Depends(get_db),
                 user=Depends(contacts_perm)):
    c = _get(db, CommunityContact, contact_id, 'Contact')
    _run(lambda: svc.save_contact(db, user, c, **body.model_dump(exclude_unset=True)))
    _audit(request, user, 'contact_updated', contact_id=c.id, fields=sorted(body.model_dump(exclude_unset=True)))
    return {'contacts': svc.contacts(db)}


@router.delete('/contacts/{contact_id}')
def delete_contact(contact_id: int, request: Request, db: Session = Depends(get_db), user=Depends(contacts_perm)):
    c = _get(db, CommunityContact, contact_id, 'Contact')
    db.delete(c)
    db.commit()
    _audit(request, user, 'contact_deleted', contact_id=contact_id)
    return {'contacts': svc.contacts(db)}
