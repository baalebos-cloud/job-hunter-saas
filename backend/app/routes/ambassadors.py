"""Marketing > Ambassadors (see services/ambassadors.py).

Console (``/api/v1/console/ambassadors``): reading needs ``ambassadors:read`` and shows
no names or emails; reviewing applications, recording training, setting terms and
tiers and recording rewards need ``ambassadors:manage`` (which also shows names).

Public (``/api/v1/ambassadors``): the application form. It refuses everything until
Legal approves the ``ambassador_applications`` sign-off, and replies the same way
whether or not an application was stored, so it cannot be used to look up emails.
Audit entries carry ids and field names only.
"""
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.core.rate_limit import hit
from backend.app.database import get_db
from backend.app.dependencies.roles import has_permission, require_console
from backend.app.models.ambassador import (Ambassador, AmbassadorApplication, AmbassadorTerm, RewardTier,
                                           TrainingModule)
from backend.app.services import ambassadors as svc
from backend.app.services.audit import actor_hash, record_event
from backend.app.services.marketing import WorkflowError

router = APIRouter(tags=['Ambassadors'])
public_router = APIRouter(tags=['Ambassadors'])
read = require_console('ambassadors:read')
manage = require_console('ambassadors:manage')

APPLY_REPLY = ('Thank you. Your application has been received. If you are selected, we will contact you at the '
               'email address you gave. To take part you will need a verified Baalebos account with that same email.')


class ApplyIn(BaseModel):
    name: str = Field(..., max_length=120)
    email: str = Field(..., max_length=254)
    school: str = Field(..., max_length=160)
    country: str = Field(..., max_length=80)
    motivation: str = Field(..., max_length=2000)
    privacy_ack: bool = False
    website: str | None = Field(None, max_length=200)      # honeypot: people never see or fill it


class DeclineIn(BaseModel):
    note: str | None = Field(None, max_length=1000)


class StatusIn(BaseModel):
    status: str = Field(..., max_length=10)


class CompletionIn(BaseModel):
    completed_on: date


class ModuleIn(BaseModel):
    title: str | None = Field(None, max_length=160)
    description: str | None = Field(None, max_length=1000)
    url: str | None = Field(None, max_length=500)
    required: bool | None = None
    active: bool | None = None


class TermIn(BaseModel):
    name: str = Field(..., max_length=80)
    starts_on: date
    ends_on: date
    target_verified: int


class TierIn(BaseModel):
    name: str = Field(..., max_length=60)
    min_verified: int
    reward: str = Field(..., max_length=300)


class RewardIn(BaseModel):
    term_id: int | None = None
    tier_id: int | None = None
    description: str | None = Field(None, max_length=300)
    issued_on: date


def _run(fn, db: Session | None = None):
    try:
        return fn()
    except (LookupError, ValueError, WorkflowError) as exc:
        if db is not None:
            db.rollback()                        # never leave a half-made change in the session
        code = 404 if isinstance(exc, LookupError) else 409 if isinstance(exc, WorkflowError) else 422
        raise HTTPException(code, str(exc)) from exc


def _get(db: Session, model, item_id: int | None, what: str):
    item = db.get(model, item_id) if item_id else None
    if not item:
        raise HTTPException(404, f'{what} not found.')
    return item


def _audit(request: Request, user, action: str, **details):
    record_event(f'ambassadors.{action}', actor=user, trace_id=getattr(request.state, 'trace_id', None),
                 details=details)


def _today() -> date:
    return datetime.utcnow().date()


def _payload(db: Session, user, term_id: int | None = None) -> dict:
    people = has_permission(db, user, 'ambassadors:manage')
    return {**svc.overview(db, _today(), settings.FRONTEND_URL, people, term_id), 'can_manage': people}


# ── Public application form ─────────────────────────────────────────────────

@public_router.get('/apply')
def application_status(db: Session = Depends(get_db)):
    return {'open': svc.applications_open(db)}


@public_router.post('/apply', status_code=202)
def apply(body: ApplyIn, request: Request, db: Session = Depends(get_db)):
    from backend.app.core.client_ip import client_ip
    if not svc.applications_open(db):
        raise HTTPException(404, 'Ambassador applications are not open.')
    if not body.privacy_ack:
        raise HTTPException(422, 'Please confirm that you have read the privacy notice.')
    allowed, retry = hit(f'ambassador-apply-ip:{client_ip(request)}', 5, 3600)
    if not allowed:
        raise HTTPException(429, 'Too many applications from this network. Please try again later.',
                            headers={'Retry-After': str(retry)})
    allowed_email, _ = hit(f'ambassador-apply-email:{actor_hash((body.email or "").strip().lower())}', 3, 86400)
    if body.website or not allowed_email:
        return {'message': APPLY_REPLY}
    stored = _run(db=db, fn=lambda: svc.submit_application(db, body.name, body.email, body.school, body.country,
                                                 body.motivation, datetime.utcnow()))
    if stored:
        record_event('ambassadors.application_received', actor=None,
                     trace_id=getattr(request.state, 'trace_id', None), details={})
    return {'message': APPLY_REPLY}


# ── Console ─────────────────────────────────────────────────────────────────

@router.get('')
def overview(term_id: int | None = None, db: Session = Depends(get_db), user=Depends(read)):
    return _payload(db, user, term_id)


@router.post('/applications/{application_id}/approve')
def approve(application_id: int, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    application = _get(db, AmbassadorApplication, application_id, 'Application')
    ambassador = _run(db=db, fn=lambda: svc.approve_application(db, user, application))
    _audit(request, user, 'application_approved', application_id=application_id, ambassador_id=ambassador.id)
    return _payload(db, user)


@router.post('/applications/{application_id}/decline')
def decline(application_id: int, body: DeclineIn, request: Request, db: Session = Depends(get_db),
            user=Depends(manage)):
    application = _get(db, AmbassadorApplication, application_id, 'Application')
    _run(db=db, fn=lambda: svc.decline_application(db, user, application, body.note))
    _audit(request, user, 'application_declined', application_id=application_id)
    return _payload(db, user)


@router.post('/{ambassador_id}/status')
def set_status(ambassador_id: int, body: StatusIn, request: Request, db: Session = Depends(get_db),
               user=Depends(manage)):
    ambassador = _get(db, Ambassador, ambassador_id, 'Ambassador')
    _run(db=db, fn=lambda: svc.set_status(db, ambassador, body.status))
    _audit(request, user, 'status_changed', ambassador_id=ambassador_id, status=body.status)
    return _payload(db, user)


@router.post('/{ambassador_id}/training/{module_id}')
def record_training(ambassador_id: int, module_id: int, body: CompletionIn, request: Request,
                    db: Session = Depends(get_db), user=Depends(manage)):
    ambassador = _get(db, Ambassador, ambassador_id, 'Ambassador')
    module = _get(db, TrainingModule, module_id, 'Training module')
    _run(db=db, fn=lambda: svc.record_completion(db, user, ambassador, module, body.completed_on, _today()))
    _audit(request, user, 'training_recorded', ambassador_id=ambassador_id, module_id=module_id,
           trained=ambassador.training_completed_at is not None)
    return _payload(db, user)


@router.post('/{ambassador_id}/rewards', status_code=201)
def add_reward(ambassador_id: int, body: RewardIn, request: Request, db: Session = Depends(get_db),
               user=Depends(manage)):
    ambassador = _get(db, Ambassador, ambassador_id, 'Ambassador')
    term = _get(db, AmbassadorTerm, body.term_id, 'Term') if body.term_id else None
    tier = _get(db, RewardTier, body.tier_id, 'Reward tier') if body.tier_id else None
    reward = _run(db=db, fn=lambda: svc.issue_reward(db, user, ambassador, term, tier, body.description, body.issued_on,
                                           _today()))
    _audit(request, user, 'reward_recorded', ambassador_id=ambassador_id, reward_id=reward.id,
           tier_id=body.tier_id, term_id=body.term_id)
    return _payload(db, user, body.term_id)


@router.post('/modules', status_code=201)
def add_module(body: ModuleIn, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    module = _run(db=db, fn=lambda: svc.save_module(db, user, None, **body.model_dump(exclude_unset=True)))
    _audit(request, user, 'module_added', module_id=module.id)
    return _payload(db, user)


@router.patch('/modules/{module_id}')
def edit_module(module_id: int, body: ModuleIn, request: Request, db: Session = Depends(get_db),
                user=Depends(manage)):
    module = _get(db, TrainingModule, module_id, 'Training module')
    fields = body.model_dump(exclude_unset=True)
    _run(db=db, fn=lambda: svc.save_module(db, user, module, **fields))
    _audit(request, user, 'module_updated', module_id=module_id, fields=sorted(fields))
    return _payload(db, user)


@router.post('/terms', status_code=201)
def add_term(body: TermIn, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    term = _run(db=db, fn=lambda: svc.save_term(db, user, None, body.name, body.starts_on, body.ends_on, body.target_verified))
    _audit(request, user, 'term_added', term_id=term.id)
    return _payload(db, user, term.id)


@router.patch('/terms/{term_id}')
def edit_term(term_id: int, body: TermIn, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    term = _get(db, AmbassadorTerm, term_id, 'Term')
    _run(db=db, fn=lambda: svc.save_term(db, user, term, body.name, body.starts_on, body.ends_on, body.target_verified))
    _audit(request, user, 'term_updated', term_id=term_id)
    return _payload(db, user, term_id)


@router.post('/tiers', status_code=201)
def add_tier(body: TierIn, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    tier = _run(db=db, fn=lambda: svc.save_tier(db, user, None, body.name, body.min_verified, body.reward))
    _audit(request, user, 'tier_added', tier_id=tier.id)
    return _payload(db, user)


@router.patch('/tiers/{tier_id}')
def edit_tier(tier_id: int, body: TierIn, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    tier = _get(db, RewardTier, tier_id, 'Reward tier')
    _run(db=db, fn=lambda: svc.save_tier(db, user, tier, body.name, body.min_verified, body.reward))
    _audit(request, user, 'tier_updated', tier_id=tier_id)
    return _payload(db, user)
