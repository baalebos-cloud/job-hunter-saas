"""Interviews and scorecards in the employer portal.

Booking, rescheduling and cancelling need ``move_candidates`` (Admins, Recruiters,
Hiring managers). Scorecard criteria per stage need ``post_jobs``. Only the people
on an interview's panel fill in its scorecards. See services/interviews.py for the
visibility rules.
"""
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import SessionLocal, get_db
from backend.app.models.application import Application
from backend.app.models.company import CompanyMember, InterviewStage, JobTeamMember
from backend.app.models.interview import Interview, InterviewPanelist, Scorecard
from backend.app.models.job import Job
from backend.app.models.user import User
from backend.app.services import interviews as iv
from backend.app.services.audit import record_event
from backend.app.services.job_plan import ensure_plan
from backend.app.services.workspace import Member, job_for, member_for, require_permission

router = APIRouter(tags=['Employer workspace'])


class CriteriaBody(BaseModel):
    criteria: list[dict] = Field(..., min_length=1, max_length=iv.MAX_CRITERIA)


class InterviewBody(BaseModel):
    stage_id: int
    starts_at: str = Field(..., max_length=40)
    duration_minutes: int = Field(45, ge=iv.DURATIONS[0], le=iv.DURATIONS[1])
    timezone: str = Field('UTC', max_length=64)
    location_kind: str = Field('video', max_length=10)
    location: str | None = Field(None, max_length=300)
    interviewer_ids: list[int] = Field(..., min_length=1, max_length=iv.MAX_PANEL)
    message: str | None = Field(None, max_length=2000)


class RescheduleBody(BaseModel):
    starts_at: str | None = Field(None, max_length=40)
    duration_minutes: int | None = Field(None, ge=iv.DURATIONS[0], le=iv.DURATIONS[1])
    timezone: str | None = Field(None, max_length=64)
    location_kind: str | None = Field(None, max_length=10)
    location: str | None = Field(None, max_length=300)
    interviewer_ids: list[int] | None = Field(None, min_length=1, max_length=iv.MAX_PANEL)
    message: str | None = Field(None, max_length=2000)


class ScorecardBody(BaseModel):
    ratings: dict = Field(default_factory=dict)
    recommendation: str = Field(..., max_length=12)
    notes: str | None = Field(None, max_length=5000)


def _trace(request: Request):
    return getattr(request.state, 'trace_id', None)


def _bad(exc: ValueError):
    return HTTPException(400, str(exc))


def _notify(interview_id: int, kind: str) -> None:
    """Runs after the response with its own session (the request's session is closed by then)."""
    db = SessionLocal()
    try:
        iv.send_notices(db, interview_id, kind)
    finally:
        db.close()


def _application(db: Session, member: Member, application_id: int) -> tuple[Application, Job]:
    app = db.get(Application, application_id)
    if not app:
        raise HTTPException(404, 'Application not found')
    try:
        job = job_for(db, member, app.job_id)
    except HTTPException:
        raise HTTPException(404, 'Application not found') from None
    if iv.only_own_interviews(member) and app.id not in iv.application_ids_for_interviewer(db, member.user.id):
        raise HTTPException(404, 'Application not found')
    return app, job


def _interview(db: Session, member: Member, interview_id: int) -> tuple[Interview, Application, Job]:
    interview = db.get(Interview, interview_id)
    if not interview:
        raise HTTPException(404, 'Interview not found')
    try:
        app, job = _application(db, member, interview.application_id)
    except HTTPException:
        raise HTTPException(404, 'Interview not found') from None
    return interview, app, job


def _panel(db: Session, member: Member, job: Job, ids: list[int]) -> list[int]:
    """Active teammates only. Anyone who cannot see this job yet joins its hiring team as an interviewer."""
    wanted = list(dict.fromkeys(ids))
    rows = {r.user_id: r for r in db.query(CompanyMember).filter(
        CompanyMember.company_id == member.company.id, CompanyMember.status == 'active',
        CompanyMember.user_id.in_(wanted or [-1]))}
    if len(rows) != len(wanted):
        raise HTTPException(400, 'Interviewers must be active members of your company team.')
    on_team = {r.user_id for r in db.query(JobTeamMember.user_id).filter(JobTeamMember.job_id == job.id)}
    for uid in wanted:
        if rows[uid].role not in ('admin', 'recruiter') and uid not in on_team:
            db.add(JobTeamMember(job_id=job.id, user_id=uid, role='interviewer'))
    return wanted


def _stage(db: Session, member: Member, job: Job, stage_id: int) -> InterviewStage:
    stage = next((s for s in ensure_plan(db, job, member.company) if s.id == stage_id), None)
    if stage is None or stage.kind != 'interview':
        raise HTTPException(400, 'Choose one of this job\'s interview stages.')
    return stage


def _users(db: Session, ids) -> dict[int, User]:
    return {u.id: u for u in db.query(User).filter(User.id.in_(list(ids) or [-1]))}


def _person(user: User | None) -> str:
    return (user.full_name or user.email.split('@')[0]) if user else 'Former teammate'


def interview_view(db: Session, interview: Interview, stage_names: dict[int, str] | None = None,
                   users: dict[int, User] | None = None) -> dict:
    panel = iv.panel_ids(interview.id, db)
    users = users if users is not None else _users(db, panel)
    stage_name = (stage_names or {}).get(interview.stage_id)
    if stage_name is None and interview.stage_id:
        stage = db.get(InterviewStage, interview.stage_id)
        stage_name = stage.name if stage else None
    return {'id': interview.id, 'application_id': interview.application_id, 'stage_id': interview.stage_id,
            'stage': stage_name or 'Interview', 'starts_at': interview.starts_at.isoformat() + 'Z',
            'duration_minutes': interview.duration_minutes, 'timezone': interview.timezone,
            'when': iv.when_text(interview), 'location_kind': interview.location_kind, 'location': interview.location,
            'message': interview.message, 'status': interview.status,
            'panel': [{'user_id': uid, 'name': _person(users.get(uid))} for uid in panel]}


# ── Criteria ────────────────────────────────────────────────────────────────

@router.put('/stages/{stage_id}/scorecard')
def set_criteria(stage_id: int, body: CriteriaBody, request: Request, db: Session = Depends(get_db),
                 member: Member = Depends(require_permission('post_jobs'))):
    stage = db.get(InterviewStage, stage_id)
    if not stage:
        raise HTTPException(404, 'Stage not found')
    job_for(db, member, stage.job_id)
    if stage.kind != 'interview':
        raise HTTPException(400, 'Only interview stages have scorecards.')
    try:
        stage.scorecard = iv.normalize_criteria(body.criteria)
    except ValueError as exc:
        raise _bad(exc) from None
    db.commit()
    record_event('job.scorecard', actor=member.user, trace_id=_trace(request),
                 details={'job_id': stage.job_id, 'stage_id': stage.id, 'criteria': len(stage.scorecard)})
    return {'stage_id': stage.id, 'criteria': stage.scorecard}


@router.get('/jobs/{job_id}/interviewers')
def possible_interviewers(job_id: int, db: Session = Depends(get_db), member: Member = Depends(member_for)):
    """Teammates who can sit on an interview panel (names and roles only)."""
    job_for(db, member, job_id)
    rows = db.query(CompanyMember).filter(CompanyMember.company_id == member.company.id,
                                          CompanyMember.status == 'active', CompanyMember.user_id.isnot(None)).all()
    users = _users(db, [r.user_id for r in rows])
    return {'people': sorted(({'user_id': r.user_id, 'name': _person(users.get(r.user_id)), 'role': r.role}
                              for r in rows if r.user_id in users), key=lambda p: p['name'].casefold())}


# ── Booking ─────────────────────────────────────────────────────────────────

@router.post('/applications/{application_id}/interviews', status_code=201)
def schedule(application_id: int, body: InterviewBody, request: Request, background: BackgroundTasks,
             db: Session = Depends(get_db), member: Member = Depends(require_permission('move_candidates'))):
    app, job = _application(db, member, application_id)
    if app.status == 'rejected':
        raise HTTPException(400, 'This applicant is declined. Undo the decline before booking an interview.')
    stage = _stage(db, member, job, body.stage_id)
    try:
        starts_at = iv.parse_start(body.starts_at)
        timezone = iv.check_timezone(body.timezone)
        location = iv.check_place(body.location_kind, body.location)
    except ValueError as exc:
        raise _bad(exc) from None
    panel = _panel(db, member, job, body.interviewer_ids)
    from backend.app.utils.sanitize import sanitize_untrusted_text
    interview = Interview(uid=iv.new_uid(), application_id=app.id, job_id=job.id, stage_id=stage.id, starts_at=starts_at,
                          duration_minutes=body.duration_minutes, timezone=timezone, location_kind=body.location_kind,
                          location=location, message=sanitize_untrusted_text(body.message or '').strip() or None,
                          status='scheduled', sequence=0, created_by=member.user.id)
    db.add(interview)
    db.flush()
    db.add_all([InterviewPanelist(interview_id=interview.id, user_id=uid) for uid in panel])
    from backend.app.routes.hr_pipeline import _move
    from backend.app.services import screening
    if app.stage_id != stage.id or app.status != 'interview':
        _move(app, stage, member.user.id)
    screening.log(app, 'interview_booked', member.user.id, stage=stage.name)
    db.commit()
    background.add_task(_notify, interview.id, 'new')
    record_event('interview.scheduled', actor=member.user, trace_id=_trace(request),
                 details={'application_id': app.id, 'interview_id': interview.id, 'panel': len(panel)})
    return interview_view(db, interview)


@router.patch('/interviews/{interview_id}')
def reschedule(interview_id: int, body: RescheduleBody, request: Request, background: BackgroundTasks,
               db: Session = Depends(get_db), member: Member = Depends(require_permission('move_candidates'))):
    interview, app, job = _interview(db, member, interview_id)
    if interview.status != 'scheduled':
        raise HTTPException(400, 'This interview was cancelled. Book a new one instead.')
    try:
        if body.starts_at is not None:
            interview.starts_at = iv.parse_start(body.starts_at)
        if body.timezone is not None:
            interview.timezone = iv.check_timezone(body.timezone)
        if body.location_kind is not None or body.location is not None:
            kind = body.location_kind or interview.location_kind
            interview.location = iv.check_place(kind, body.location if body.location is not None else interview.location)
            interview.location_kind = kind
    except ValueError as exc:
        raise _bad(exc) from None
    if body.duration_minutes is not None:
        interview.duration_minutes = body.duration_minutes
    if body.message is not None:
        from backend.app.utils.sanitize import sanitize_untrusted_text
        interview.message = sanitize_untrusted_text(body.message).strip() or None
    removed: list[int] = []
    if body.interviewer_ids is not None:
        panel = _panel(db, member, job, body.interviewer_ids)
        current = iv.panel_ids(interview.id, db)
        removed = [u for u in current if u not in panel]
        db.query(InterviewPanelist).filter(InterviewPanelist.interview_id == interview.id,
                                           InterviewPanelist.user_id.in_(removed or [-1])).delete(synchronize_session=False)
        db.add_all([InterviewPanelist(interview_id=interview.id, user_id=u) for u in panel if u not in current])
    interview.sequence += 1
    db.commit()
    background.add_task(_notify, interview.id, 'updated')
    record_event('interview.updated', actor=member.user, trace_id=_trace(request),
                 details={'interview_id': interview.id, 'removed_from_panel': len(removed)})
    return interview_view(db, interview)


@router.post('/interviews/{interview_id}/cancel')
def cancel(interview_id: int, request: Request, background: BackgroundTasks, db: Session = Depends(get_db),
           member: Member = Depends(require_permission('move_candidates'))):
    interview, app, _ = _interview(db, member, interview_id)
    if interview.status == 'cancelled':
        raise HTTPException(400, 'This interview is already cancelled.')
    interview.status = 'cancelled'
    interview.sequence += 1
    from backend.app.services import screening
    screening.log(app, 'interview_cancelled', member.user.id)
    db.commit()
    background.add_task(_notify, interview.id, 'cancelled')
    record_event('interview.cancelled', actor=member.user, trace_id=_trace(request), details={'interview_id': interview.id})
    return interview_view(db, interview)


# ── Reading ─────────────────────────────────────────────────────────────────

@router.get('/applications/{application_id}/interviews')
def application_interviews(application_id: int, db: Session = Depends(get_db), member: Member = Depends(member_for)):
    app, job = _application(db, member, application_id)
    rows = db.query(Interview).filter(Interview.application_id == app.id).order_by(Interview.starts_at).all()
    if iv.only_own_interviews(member):
        mine = iv.interview_ids_for(db, member.user.id)
        rows = [r for r in rows if r.id in mine]
    stage_names = {s.id: s.name for s in ensure_plan(db, job, member.company)}
    cards = db.query(Scorecard).filter(Scorecard.application_id == app.id).order_by(Scorecard.submitted_at).all()
    can_read = app.id in iv.visible_application_ids(db, member, [app.id])
    users = _users(db, {c.user_id for c in cards} | {p for r in rows for p in iv.panel_ids(r.id, db)})
    out = []
    for r in rows:
        view = interview_view(db, r, stage_names, users)
        mine_here = [c for c in cards if c.interview_id == r.id]
        view['scorecards'] = [iv.card_view(c, users) for c in mine_here if can_read or c.user_id == member.user.id]
        view['scorecards_submitted'] = len(mine_here)
        out.append(view)
    expected = sum(len(v['panel']) for v in out if v['status'] == 'scheduled')
    return {'interviews': out, 'can_read_scorecards': can_read,
            'summary': iv.summary(cards, expected) if can_read else {'submitted': len(cards), 'expected': expected, 'hidden': True},
            'rating_labels': iv.RATING_LABELS, 'recommendation_labels': iv.RECOMMENDATION_LABELS}


@router.get('/interviews/mine')
def my_interviews(db: Session = Depends(get_db), member: Member = Depends(member_for)):
    """Interviews this person is on the panel for, newest first, with their scorecard status."""
    ids = iv.interview_ids_for(db, member.user.id)
    rows = (db.query(Interview).filter(Interview.id.in_(ids or [-1]))
            .order_by(Interview.starts_at.desc()).limit(200).all())
    rows = [r for r in rows if db.get(Job, r.job_id) and db.get(Job, r.job_id).company_id == member.company.id]
    mine = {c.interview_id: c for c in db.query(Scorecard).filter(Scorecard.user_id == member.user.id,
                                                                   Scorecard.interview_id.in_([r.id for r in rows] or [-1]))}
    out = []
    for r in rows:
        app, job = db.get(Application, r.application_id), db.get(Job, r.job_id)
        stage = db.get(InterviewStage, r.stage_id) if r.stage_id else None
        view = interview_view(db, r)
        view.update({
            'job_id': job.id, 'job_title': job.title,
            'applicant_name': (app.applicant_details or {}).get('full_name') or (app.user.full_name if app.user else 'Applicant'),
            'criteria': criteria_snapshot(stage, mine.get(r.id)),
            'my_scorecard': iv.card_view(mine[r.id], {member.user.id: member.user}) if r.id in mine else None,
            'can_score': r.status == 'scheduled' and r.starts_at <= datetime.utcnow(),
        })
        out.append(view)
    return {'interviews': out, 'rating_labels': iv.RATING_LABELS, 'recommendation_labels': iv.RECOMMENDATION_LABELS}


def criteria_snapshot(stage: InterviewStage | None, card: Scorecard | None) -> list[dict]:
    return card.criteria if card else iv.criteria_of(stage)


# ── Scorecards ──────────────────────────────────────────────────────────────

@router.put('/interviews/{interview_id}/scorecard')
def submit_scorecard(interview_id: int, body: ScorecardBody, request: Request, db: Session = Depends(get_db),
                     member: Member = Depends(member_for)):
    interview = db.get(Interview, interview_id)
    if not interview or member.user.id not in iv.panel_ids(interview_id, db):
        raise HTTPException(404, 'Interview not found')
    job = db.get(Job, interview.job_id)
    if not job or job.company_id != member.company.id:
        raise HTTPException(404, 'Interview not found')
    if interview.status != 'scheduled':
        raise HTTPException(400, 'This interview was cancelled.')
    if interview.starts_at > datetime.utcnow():
        raise HTTPException(400, 'You can fill in the scorecard once the interview has started.')
    card = db.query(Scorecard).filter(Scorecard.interview_id == interview.id, Scorecard.user_id == member.user.id).first()
    stage = db.get(InterviewStage, interview.stage_id) if interview.stage_id else None
    criteria = criteria_snapshot(stage, card)
    try:
        ratings, notes = iv.validate_scorecard(criteria, body.ratings, body.recommendation, body.notes)
    except ValueError as exc:
        raise _bad(exc) from None
    if card is None:
        card = Scorecard(interview_id=interview.id, application_id=interview.application_id, user_id=member.user.id,
                         criteria=criteria)
        db.add(card)
    card.ratings, card.notes, card.recommendation = ratings, notes, body.recommendation
    card.updated_at = datetime.utcnow()
    db.commit()
    record_event('interview.scorecard', actor=member.user, trace_id=_trace(request),
                 details={'interview_id': interview.id, 'recommendation': body.recommendation})
    return iv.card_view(card, {member.user.id: member.user})
