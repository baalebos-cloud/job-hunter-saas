"""Pipeline actions on applications: move between stages (one or many), decline with a
rejection email template, undo a decline, and edit the company's rejection templates.

People decide here. Nothing in this module declines anyone because of a score: the only
automatic decline happens at apply time, on a must-have answer the candidate gave, when
the employer switched that on (see services/screening.py), and it can be undone here.
"""
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models.application import Application
from backend.app.models.company import InterviewStage
from backend.app.services import screening
from backend.app.services.audit import record_event
from backend.app.services.job_plan import ensure_plan
from backend.app.services.workspace import Member, job_for, member_for, require_permission

router = APIRouter(tags=['Employer workspace'])
MAX_BULK = 100
STATUS_FOR_KIND = {'interview': 'interview', 'offer': 'offer'}


class StageBody(BaseModel):
    stage_id: int


class DeclineBody(BaseModel):
    send_email: bool = True
    template_id: str | None = Field(None, max_length=40)


class BulkBody(BaseModel):
    application_ids: list[int] = Field(..., min_length=1, max_length=MAX_BULK)
    action: str = Field(..., pattern='^(move|reject)$')
    stage_id: int | None = None
    send_email: bool = True
    template_id: str | None = Field(None, max_length=40)


class TemplatesBody(BaseModel):
    templates: list[dict] = Field(..., min_length=1, max_length=screening.MAX_TEMPLATES)


def _trace(request: Request):
    return getattr(request.state, 'trace_id', None)


def _application(db: Session, member: Member, application_id: int) -> Application:
    app = db.get(Application, application_id)
    if not app:
        raise HTTPException(404, 'Application not found')
    try:
        job_for(db, member, app.job_id)
    except HTTPException:
        raise HTTPException(404, 'Application not found') from None
    return app


def _template(member: Member, template_id: str | None) -> dict:
    templates = screening.templates_of(member.company)
    if not template_id:
        return templates[0]
    found = next((t for t in templates if t['id'] == template_id), None)
    if found is None:
        raise HTTPException(400, 'That rejection template no longer exists. Choose another.')
    return found


def _stage(db: Session, member: Member, job_id: int, stage_id: int) -> InterviewStage:
    job = job_for(db, member, job_id)
    stage = next((s for s in ensure_plan(db, job, member.company) if s.id == stage_id), None)
    if stage is None:
        raise HTTPException(400, 'That stage is not part of this job\'s hiring plan.')
    return stage


def _move(app: Application, stage: InterviewStage, by: int) -> bool:
    """Place the application in ``stage``. Returns True if it moved into an interview or offer status."""
    status = STATUS_FOR_KIND.get(stage.kind)
    if status == 'offer' and app.status == 'hired':
        status = 'hired'        # an accepted offer keeps the candidate Hired in the offer stage
    if status is None:      # back to the review stage
        status = app.status if app.status in ('pending', 'reviewed', 'submitted_internal') else 'reviewed'
    entered = status in ('interview', 'offer') and app.status != status
    if app.status == 'rejected':
        screening.reactivate(app, by=by, status=status)
    else:
        app.status = status
    if app.stage_id != stage.id:
        screening.log(app, 'moved', by, stage=stage.name)
    app.stage_id = stage.id
    return entered


def _notify(background: BackgroundTasks, app: Application) -> None:
    from backend.app.services.notification_service import send_application_confirmation
    if app.user:
        background.add_task(send_application_confirmation, to_email=app.user.email,
                            full_name=app.user.full_name or app.user.email,
                            job_title=f"Status Update: {app.status.upper()} — {app.job.title if app.job else 'Role'}",
                            company=app.job.company if app.job else 'the company')


def _decline(db: Session, member: Member, apps: list[Application], body) -> int:
    """Decline now; the email (if chosen) is sent straight away. Returns how many emails went out."""
    template = _template(member, body.template_id) if body.send_email else None
    now = datetime.utcnow()
    for app in apps:
        screening.decline(app, by=member.user.id, reason='manual', template=template, now=now)
    db.commit()
    return screening.send_due(db, now, limit=len(apps), ids=[a.id for a in apps]) if template else 0


def application_view(app: Application, now: datetime | None = None) -> dict:
    """Screening and decline details the employer sees for one application."""
    now = now or datetime.utcnow()
    pending = app.decline_email_due_at is not None and app.decline_email_sent_at is None
    return {
        'screening': app.screening,
        'requirements': app.requirements,
        'declined_at': app.declined_at,
        'decline_reason': app.decline_reason,
        'decline_email_due_at': app.decline_email_due_at if pending else None,
        'decline_email_sent_at': app.decline_email_sent_at,
        'can_undo': app.status == 'rejected',
        'history': [{k: e.get(k) for k in ('at', 'action', 'reason', 'stage')} for e in (app.decision_log or [])][-10:],
    }


@router.patch('/applications/{application_id}/stage')
def move_application(application_id: int, body: StageBody, request: Request, background: BackgroundTasks,
                     db: Session = Depends(get_db), member: Member = Depends(require_permission('move_candidates'))):
    app = _application(db, member, application_id)
    stage = _stage(db, member, app.job_id, body.stage_id)
    if _move(app, stage, member.user.id):
        _notify(background, app)
    db.commit()
    record_event('application.stage', actor=member.user, trace_id=_trace(request),
                 details={'application_id': app.id, 'stage_id': stage.id})
    return {'application_id': app.id, 'status': app.status, 'stage_id': app.stage_id, 'stage': stage.name}


@router.post('/applications/{application_id}/decline')
def decline_application(application_id: int, body: DeclineBody, request: Request, db: Session = Depends(get_db),
                        member: Member = Depends(require_permission('move_candidates'))):
    app = _application(db, member, application_id)
    if app.status == 'rejected':
        raise HTTPException(400, 'This application is already declined.')
    sent = _decline(db, member, [app], body)
    record_event('application.decline', actor=member.user, trace_id=_trace(request),
                 details={'application_id': app.id, 'email': body.send_email})
    return {'application_id': app.id, 'status': app.status, 'emails_sent': sent, **application_view(app)}


@router.post('/applications/{application_id}/undo-decline')
def undo_decline(application_id: int, request: Request, db: Session = Depends(get_db),
                 member: Member = Depends(require_permission('move_candidates'))):
    app = _application(db, member, application_id)
    if app.status != 'rejected':
        raise HTTPException(400, 'This application is not declined.')
    email_stopped = screening.undo_decline(app, by=member.user.id)
    db.commit()
    record_event('application.undo_decline', actor=member.user, trace_id=_trace(request),
                 details={'application_id': app.id})
    return {'application_id': app.id, 'status': app.status, 'email_stopped': email_stopped,
            'message': 'Decline undone. The email was not sent.' if email_stopped else
                       'Decline undone. The candidate had already received the decline email.'}


@router.post('/jobs/{job_id}/applications/bulk')
def bulk_action(job_id: int, body: BulkBody, request: Request, background: BackgroundTasks,
                db: Session = Depends(get_db), member: Member = Depends(require_permission('move_candidates'))):
    job = job_for(db, member, job_id)
    ids = list(dict.fromkeys(body.application_ids))
    apps = db.query(Application).filter(Application.job_id == job.id, Application.id.in_(ids)).all()
    if len(apps) != len(ids):
        raise HTTPException(400, 'Some selected applicants are not on this job. Refresh and try again.')
    emails = 0
    if body.action == 'move':
        if body.stage_id is None:
            raise HTTPException(400, 'Choose the stage to move them to.')
        stage = _stage(db, member, job.id, body.stage_id)
        for app in apps:
            if _move(app, stage, member.user.id):
                _notify(background, app)
        db.commit()
        changed = len(apps)
    else:
        targets = [a for a in apps if a.status != 'rejected']
        emails = _decline(db, member, targets, body) if targets else 0
        changed = len(targets)
    record_event('application.bulk', actor=member.user, trace_id=_trace(request),
                 details={'job_id': job.id, 'action': body.action, 'count': changed})
    return {'action': body.action, 'updated': changed, 'emails_sent': emails}


@router.get('/company/rejection-templates')
def rejection_templates(member: Member = Depends(member_for)):
    return {'templates': screening.templates_of(member.company), 'placeholders': list(screening.PLACEHOLDERS),
            'can_edit': member.can('manage_team')}


@router.put('/company/rejection-templates')
def save_rejection_templates(body: TemplatesBody, request: Request, db: Session = Depends(get_db),
                             member: Member = Depends(require_permission('manage_team'))):
    try:
        templates = screening.normalize_templates(body.templates)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    member.company.rejection_templates = templates
    db.commit()
    record_event('company.rejection_templates', actor=member.user, trace_id=_trace(request),
                 details={'company_id': member.company.id, 'templates': len(templates)})
    return {'templates': templates, 'placeholders': list(screening.PLACEHOLDERS), 'can_edit': True}

