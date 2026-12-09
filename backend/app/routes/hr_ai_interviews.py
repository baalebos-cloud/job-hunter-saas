"""Written AI interviews in the employer portal (see services/ai_interviews.py for the rules).

Company Admins turn the feature on (``manage_team``). People who post jobs write each
job's setup (``post_jobs``). People who move candidates send and cancel (``move_candidates``).
Reading follows the application's rules: Interviewers only see applicants they are
booked to interview.
"""
from datetime import datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import SessionLocal, get_db
from backend.app.models.ai_interview import AiInterview
from backend.app.models.application import Application
from backend.app.models.user import User
from backend.app.routes.hr_interviews import _application
from backend.app.services import ai_interviews as ai
from backend.app.services import compliance
from backend.app.services import screening
from backend.app.services.audit import record_event
from backend.app.services.job_plan import ensure_plan
from backend.app.services.workspace import Member, job_for, member_for, require_permission

router = APIRouter(tags=['Employer workspace'])


class SettingsBody(BaseModel):
    enabled: bool


class SetupBody(BaseModel):
    stage_id: int | None = None
    questions: list[dict] = Field(..., max_length=ai.MAX_QUESTIONS + 2)
    look_for: list[str] = Field(default_factory=list, max_length=ai.MAX_LOOK_FOR + 2)
    follow_ups: bool = False
    deadline_days: int = ai.DEFAULT_DEADLINE_DAYS


def _trace(request: Request):
    return getattr(request.state, 'trace_id', None)


def _notify(ai_id: int, kind: str) -> None:
    db = SessionLocal()
    try:
        ai.notify(db, ai_id, kind)
    finally:
        db.close()


def _summarize(ai_id: int) -> None:
    db = SessionLocal()
    try:
        ai.build_summary(db, ai_id)
    finally:
        db.close()


LEGAL_WAIT = 'Waiting for Baalebos legal review. Written AI interviews can be used once our legal team approves them.'


def _legal_approved(db: Session) -> bool:
    return compliance.feature_approved(db, 'ai_interviews')


def _require_enabled(db: Session, member: Member) -> None:
    if not _legal_approved(db):
        raise HTTPException(409, LEGAL_WAIT)
    if not member.company.ai_interviews_enabled:
        raise HTTPException(400, 'Written AI interviews are off for your company. An Admin can turn them on in the Company tab.')


def _users(db: Session, rows: list[AiInterview]) -> dict[int, User]:
    ids = {r.sent_by for r in rows if r.sent_by}
    return {u.id: u for u in db.query(User).filter(User.id.in_(ids or [-1]))}


def _interview(db: Session, member: Member, ai_id: int):
    row = db.get(AiInterview, ai_id)
    if not row:
        raise HTTPException(404, 'Interview not found')
    try:
        app, job = _application(db, member, row.application_id)
    except HTTPException:
        raise HTTPException(404, 'Interview not found') from None
    return row, app, job


# ── Company switch ──────────────────────────────────────────────────────────

@router.put('/company/ai-interview-settings')
def settings(body: SettingsBody, request: Request, db: Session = Depends(get_db),
             member: Member = Depends(require_permission('manage_team'))):
    if body.enabled and not _legal_approved(db):     # turning it off is always allowed
        raise HTTPException(409, LEGAL_WAIT)
    member.company.ai_interviews_enabled = body.enabled
    db.commit()
    record_event('ai_interview.settings', actor=member.user, trace_id=_trace(request), details={'enabled': body.enabled})
    return {'enabled': body.enabled}


# ── Job setup ───────────────────────────────────────────────────────────────

@router.get('/jobs/{job_id}/ai-interview')
def get_setup(job_id: int, db: Session = Depends(get_db), member: Member = Depends(member_for)):
    job = job_for(db, member, job_id)
    stages = [{'id': s.id, 'name': s.name} for s in ensure_plan(db, job, member.company) if s.kind == 'interview']
    setup = ai.setup_of(job)
    skills = [s for s in (job.skills or []) if isinstance(s, str)][:ai.MAX_LOOK_FOR] if isinstance(job.skills, list) else []
    return {'enabled': bool(member.company.ai_interviews_enabled), 'legal_approved': _legal_approved(db),
            'setup': setup, 'stages': stages,
            'suggested_look_for': skills, 'can_edit': member.can('post_jobs'),
            'limits': {'min_questions': ai.MIN_QUESTIONS, 'max_questions': ai.MAX_QUESTIONS,
                       'max_look_for': ai.MAX_LOOK_FOR, 'deadline_days': list(ai.DEADLINE_DAYS)}}


@router.put('/jobs/{job_id}/ai-interview')
def save_setup(job_id: int, body: SetupBody, request: Request, db: Session = Depends(get_db),
               member: Member = Depends(require_permission('post_jobs'))):
    _require_enabled(db, member)
    job = job_for(db, member, job_id)
    stage_ids = [s.id for s in ensure_plan(db, job, member.company) if s.kind == 'interview']
    try:
        job.ai_interview = ai.validate_setup(body.model_dump(), stage_ids)
    except ai.AiInterviewError as exc:
        raise HTTPException(400, str(exc)) from None
    db.commit()
    record_event('ai_interview.setup', actor=member.user, trace_id=_trace(request),
                 details={'job_id': job.id, 'questions': len(job.ai_interview['questions'])})
    return {'setup': job.ai_interview}


@router.post('/jobs/{job_id}/ai-interview/suggest')
def suggest(job_id: int, db: Session = Depends(get_db), member: Member = Depends(require_permission('post_jobs'))):
    """Draft questions from the job ad. Nothing is saved: a person edits and approves them."""
    _require_enabled(db, member)
    job = job_for(db, member, job_id)
    if len((job.description or '').strip()) < 80:
        raise HTTPException(400, 'Add a fuller job description first; suggestions are drafted from it.')
    questions = ai.suggest_questions(job.title or '', job.description or '')
    if questions is None:
        raise HTTPException(503, 'AI suggestions are unavailable right now. You can write the questions yourself.')
    return {'questions': questions}


# ── Sending ─────────────────────────────────────────────────────────────────

@router.post('/applications/{application_id}/ai-interview', status_code=201)
def send(application_id: int, request: Request, background: BackgroundTasks, db: Session = Depends(get_db),
         member: Member = Depends(require_permission('move_candidates'))):
    _require_enabled(db, member)
    app, job = _application(db, member, application_id)
    # Lock the applicant's row so two teammates sending at once cannot both pass the
    # one-open-interview check: the second waits here, then sees the first interview.
    app = (db.query(Application).filter(Application.id == app.id)
           .populate_existing().with_for_update().one())
    setup = ai.setup_of(job)
    if not setup:
        raise HTTPException(400, 'Set up the written AI interview for this job first (My jobs → AI interview).')
    if app.status in ('rejected', 'hired'):
        raise HTTPException(400, 'This applicant is no longer in the running.' if app.status == 'rejected'
                            else 'This applicant is already hired.')
    if app.user_id is None:
        raise HTTPException(400, 'This applicant has no Baalebos account to answer in.')
    if ai.open_for(db, app.id):
        raise HTTPException(409, 'This applicant already has a written interview open.')
    stage = next((s for s in ensure_plan(db, job, member.company) if s.id == setup.get('stage_id')), None)
    if stage is None or stage.kind != 'interview':
        raise HTTPException(400, 'The stage in this job’s AI interview setup no longer exists. Edit the setup.')
    now = datetime.utcnow()
    row = AiInterview(application_id=app.id, job_id=job.id, stage_id=stage.id, status='sent',
                      questions=setup['questions'], look_for=setup.get('look_for') or [],
                      follow_ups=bool(setup.get('follow_ups')), answers=[], summary_status='none',
                      deadline_at=now + timedelta(days=int(setup.get('deadline_days') or ai.DEFAULT_DEADLINE_DAYS)),
                      sent_by=member.user.id, sent_at=now)
    db.add(row)
    from backend.app.routes.hr_pipeline import _move
    if app.stage_id != stage.id or app.status != 'interview':
        _move(app, stage, member.user.id)
    screening.log(app, 'ai_interview_sent', member.user.id, stage=stage.name)
    db.commit()
    background.add_task(_notify, row.id, 'new')
    record_event('ai_interview.sent', actor=member.user, trace_id=_trace(request),
                 details={'application_id': app.id, 'ai_interview_id': row.id})
    return {**ai.view(row, _users(db, [row])), 'message': f'Sent. The candidate has until {ai.deadline_text(row)}.'}


@router.post('/ai-interviews/{ai_id}/cancel')
def cancel(ai_id: int, request: Request, background: BackgroundTasks, db: Session = Depends(get_db),
           member: Member = Depends(require_permission('move_candidates'))):
    row, app, _job = _interview(db, member, ai_id)
    if ai.status_of(row) not in ai.OPEN_STATUSES:
        raise HTTPException(400, 'Only an interview the candidate has not finished can be cancelled.')
    row.status, row.closed_at, row.closed_by = 'cancelled', datetime.utcnow(), member.user.id
    screening.log(app, 'ai_interview_cancelled', member.user.id)
    db.commit()
    background.add_task(_notify, row.id, 'cancelled')
    record_event('ai_interview.cancelled', actor=member.user, trace_id=_trace(request), details={'ai_interview_id': row.id})
    return {**ai.view(row, _users(db, [row])), 'message': 'Cancelled. The candidate was told.'}


@router.post('/ai-interviews/{ai_id}/summary')
def retry_summary(ai_id: int, db: Session = Depends(get_db), member: Member = Depends(require_permission('move_candidates'))):
    row, _app, _job = _interview(db, member, ai_id)
    if row.status != 'completed':
        raise HTTPException(400, 'Quotes are picked once the candidate finishes.')
    if row.summary_status == 'ready':
        return ai.view(row, _users(db, [row]))
    status = ai.build_summary(db, row.id)
    if status != 'ready':
        raise HTTPException(503, 'AI is unavailable right now. The full transcript is below.')
    db.refresh(row)
    return ai.view(row, _users(db, [row]))


# ── Reading ─────────────────────────────────────────────────────────────────

@router.get('/applications/{application_id}/ai-interviews')
def list_for_application(application_id: int, db: Session = Depends(get_db), member: Member = Depends(member_for)):
    app, job = _application(db, member, application_id)
    rows = (db.query(AiInterview).filter(AiInterview.application_id == app.id)
            .order_by(AiInterview.sent_at.desc()).all())
    users = _users(db, rows)
    has_open = any(ai.status_of(r) in ai.OPEN_STATUSES for r in rows)
    legal = _legal_approved(db)
    return {'interviews': [ai.view(r, users) for r in rows], 'enabled': bool(member.company.ai_interviews_enabled),
            'legal_approved': legal,
            'setup_ready': ai.setup_of(job) is not None,
            'can_send': (member.can('move_candidates') and legal and bool(member.company.ai_interviews_enabled)
                         and ai.setup_of(job) is not None and not has_open
                         and app.status not in ('rejected', 'hired') and app.user_id is not None)}
