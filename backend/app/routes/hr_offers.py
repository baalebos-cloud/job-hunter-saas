"""Offers in the employer portal (see services/offers.py for the rules).

Admins and Recruiters draft, send, revise and withdraw (``make_offers``). Admins approve
when the company requires it (``approve_offers``). Hiring managers can read the offers
on jobs they are on. Interviewers do not see offers.
"""
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import SessionLocal, get_db
from backend.app.models.application import Application
from backend.app.models.job import Job
from backend.app.models.offer import OPEN_STATUSES, Offer
from backend.app.models.user import User
from backend.app.services import offers as of
from backend.app.services import screening
from backend.app.services.audit import record_event
from backend.app.services.job_plan import ensure_plan
from backend.app.services.workspace import Member, job_for, member_for, require_permission

router = APIRouter(tags=['Employer workspace'])


class OfferBody(BaseModel):
    title: str = Field(..., max_length=200)
    pay_amount: str = Field(..., max_length=20)
    currency: str = Field(..., max_length=10)
    pay_period: str = Field(..., max_length=10)
    start_date: str = Field(..., max_length=10)
    expires_on: str = Field(..., max_length=10)
    message: str | None = Field(None, max_length=5000)


class OfferSettingsBody(BaseModel):
    approval_required: bool


def _trace(request: Request):
    return getattr(request.state, 'trace_id', None)


def _notify(offer_id: int, kind: str, actor_id: int | None = None) -> None:
    db = SessionLocal()
    try:
        of.notify(db, offer_id, kind, actor_id)
    finally:
        db.close()


def _no_interviewers(member: Member) -> None:
    if member.role == 'interviewer' and not member.platform_owner:
        raise HTTPException(404, 'Application not found')


def _application(db: Session, member: Member, application_id: int) -> tuple[Application, Job]:
    _no_interviewers(member)
    app = db.get(Application, application_id)
    if not app:
        raise HTTPException(404, 'Application not found')
    try:
        job = job_for(db, member, app.job_id)
    except HTTPException:
        raise HTTPException(404, 'Application not found') from None
    return app, job


def _offer(db: Session, member: Member, offer_id: int) -> tuple[Offer, Application, Job]:
    offer = db.get(Offer, offer_id)
    if not offer:
        raise HTTPException(404, 'Offer not found')
    try:
        app, job = _application(db, member, offer.application_id)
    except HTTPException:
        raise HTTPException(404, 'Offer not found') from None
    return offer, app, job


def _fields(body: OfferBody) -> dict:
    try:
        return of.validate(body.model_dump())
    except of.OfferError as exc:
        raise HTTPException(400, str(exc)) from None


def _users(db: Session, offers: list[Offer]) -> dict[int, User]:
    ids = {uid for o in offers for uid in (o.created_by, o.submitted_by, o.approved_by, o.sent_by) if uid}
    return {u.id: u for u in db.query(User).filter(User.id.in_(ids or [-1]))}


def _out(db: Session, offer: Offer) -> dict:
    return of.view(offer, _users(db, [offer]))


def _send(db: Session, member: Member, offer: Offer, app: Application, job: Job, background: BackgroundTasks) -> str:
    """Send ``offer`` to the candidate now. Returns the email kind (new | updated)."""
    fields = {k: getattr(offer, k) for k in ('title', 'pay_amount', 'currency', 'pay_period', 'start_date', 'expires_on', 'message')}
    try:
        of.validate(fields)          # dates may have passed since the draft was saved
    except of.OfferError as exc:
        raise HTTPException(400, f'{exc} Edit the offer before sending it.') from None
    now = datetime.utcnow()
    replaced = (db.query(Offer).filter(Offer.application_id == app.id, Offer.status == 'sent', Offer.id != offer.id).all())
    for old in replaced:
        old.status = 'expired' if of.is_expired(old) else 'revised'
        old.closed_at, old.closed_by = now, member.user.id
    offer.status, offer.sent_at, offer.sent_by = 'sent', now, member.user.id
    if member.company.offer_approval_required and offer.approved_by is None:
        offer.approved_by, offer.approved_at = member.user.id, now     # an Admin sending is the approval
    plan = ensure_plan(db, job, member.company)
    from backend.app.routes.hr_pipeline import _move
    if app.stage_id != plan[-1].id or app.status != 'offer':
        _move(app, plan[-1], member.user.id)
    screening.log(app, 'offer_sent', member.user.id, offer_version=offer.version)
    db.commit()
    kind = 'updated' if replaced else 'new'
    background.add_task(_notify, offer.id, kind)
    return kind


@router.get('/applications/{application_id}/offers')
def list_offers(application_id: int, db: Session = Depends(get_db), member: Member = Depends(member_for)):
    app, _job = _application(db, member, application_id)
    rows = of.history(db, app.id)
    users = _users(db, rows)
    return {'offers': [of.view(o, users) for o in rows],
            'can_make': member.can('make_offers'), 'can_approve': member.can('approve_offers'),
            'approval_required': bool(member.company.offer_approval_required),
            'pay_periods': of.PAY_PERIODS}


@router.post('/applications/{application_id}/offers', status_code=201)
def create_offer(application_id: int, body: OfferBody, request: Request, db: Session = Depends(get_db),
                 member: Member = Depends(require_permission('make_offers'))):
    app, job = _application(db, member, application_id)
    if app.status == 'rejected':
        raise HTTPException(400, 'This applicant is declined. Undo the decline before making an offer.')
    rows = of.history(db, app.id)
    if any(o.status == 'accepted' for o in rows):
        raise HTTPException(409, 'This candidate has already accepted an offer.')
    if any(o.status in ('draft', 'awaiting_approval') for o in rows):
        raise HTTPException(409, 'There is already a draft offer for this candidate. Edit, send or withdraw it first.')
    offer = Offer(application_id=app.id, job_id=job.id, version=of.next_version(db, app.id), status='draft',
                  created_by=member.user.id, **_fields(body))
    db.add(offer)
    db.flush()
    screening.log(app, 'offer_drafted', member.user.id, offer_version=offer.version)
    db.commit()
    record_event('offer.drafted', actor=member.user, trace_id=_trace(request),
                 details={'application_id': app.id, 'offer_id': offer.id, 'version': offer.version})
    return _out(db, offer)


@router.patch('/offers/{offer_id}')
def edit_offer(offer_id: int, body: OfferBody, db: Session = Depends(get_db),
               member: Member = Depends(require_permission('make_offers'))):
    offer, _app, _job = _offer(db, member, offer_id)
    if offer.status != 'draft':
        raise HTTPException(400, 'Only a draft can be edited. To change a sent offer, make a new version.')
    for key, value in _fields(body).items():
        setattr(offer, key, value)
    db.commit()
    return _out(db, offer)


@router.post('/offers/{offer_id}/send')
def send_offer(offer_id: int, request: Request, background: BackgroundTasks, db: Session = Depends(get_db),
               member: Member = Depends(require_permission('make_offers'))):
    offer, app, job = _offer(db, member, offer_id)
    if offer.status != 'draft':
        raise HTTPException(400, 'Only a draft can be sent.')
    if app.status == 'rejected':
        raise HTTPException(400, 'This applicant is declined. Undo the decline before sending an offer.')
    if member.company.offer_approval_required and not member.can('approve_offers'):
        offer.status, offer.submitted_by = 'awaiting_approval', member.user.id
        screening.log(app, 'offer_submitted', member.user.id, offer_version=offer.version)
        db.commit()
        background.add_task(_notify, offer.id, 'approval', member.user.id)
        record_event('offer.submitted', actor=member.user, trace_id=_trace(request), details={'offer_id': offer.id})
        return {**_out(db, offer), 'message': 'Sent to your admins for approval. The candidate gets it once it is approved.'}
    _send(db, member, offer, app, job, background)
    record_event('offer.sent', actor=member.user, trace_id=_trace(request), details={'offer_id': offer.id})
    return {**_out(db, offer), 'message': 'Offer sent. The candidate can accept or decline it in Baalebos.'}


@router.post('/offers/{offer_id}/approve')
def approve_offer(offer_id: int, request: Request, background: BackgroundTasks, db: Session = Depends(get_db),
                  member: Member = Depends(require_permission('approve_offers'))):
    offer, app, job = _offer(db, member, offer_id)
    if offer.status != 'awaiting_approval':
        raise HTTPException(400, 'This offer is not waiting for approval.')
    if app.status == 'rejected':
        raise HTTPException(400, 'This applicant is declined. Undo the decline before sending an offer.')
    offer.approved_by, offer.approved_at = member.user.id, datetime.utcnow()
    _send(db, member, offer, app, job, background)
    record_event('offer.approved', actor=member.user, trace_id=_trace(request), details={'offer_id': offer.id})
    return {**_out(db, offer), 'message': 'Approved and sent to the candidate.'}


@router.post('/offers/{offer_id}/return')
def return_offer(offer_id: int, db: Session = Depends(get_db),
                 member: Member = Depends(require_permission('approve_offers'))):
    offer, app, _job = _offer(db, member, offer_id)
    if offer.status != 'awaiting_approval':
        raise HTTPException(400, 'This offer is not waiting for approval.')
    offer.status, offer.submitted_by = 'draft', None
    screening.log(app, 'offer_returned', member.user.id, offer_version=offer.version)
    db.commit()
    return {**_out(db, offer), 'message': 'Sent back as a draft. Nothing went to the candidate.'}


@router.post('/offers/{offer_id}/withdraw')
def withdraw_offer(offer_id: int, request: Request, background: BackgroundTasks, db: Session = Depends(get_db),
                   member: Member = Depends(require_permission('make_offers'))):
    offer, app, _job = _offer(db, member, offer_id)
    if of.status_of(offer) not in OPEN_STATUSES:
        raise HTTPException(400, 'Only a draft, an offer awaiting approval or a sent offer can be withdrawn.')
    was_sent = offer.status == 'sent'
    offer.status, offer.closed_at, offer.closed_by = 'withdrawn', datetime.utcnow(), member.user.id
    screening.log(app, 'offer_withdrawn', member.user.id, offer_version=offer.version)
    db.commit()
    if was_sent:
        background.add_task(_notify, offer.id, 'withdrawn')
    record_event('offer.withdrawn', actor=member.user, trace_id=_trace(request), details={'offer_id': offer.id})
    return {**_out(db, offer), 'message': 'Offer withdrawn. The candidate was told.' if was_sent else 'Draft withdrawn.'}


@router.put('/company/offer-settings')
def offer_settings(body: OfferSettingsBody, request: Request, db: Session = Depends(get_db),
                   member: Member = Depends(require_permission('manage_team'))):
    member.company.offer_approval_required = body.approval_required
    db.commit()
    record_event('offer.settings', actor=member.user, trace_id=_trace(request),
                 details={'approval_required': body.approval_required})
    return {'approval_required': body.approval_required}
