from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks
from sqlalchemy.orm import Session
from typing import Optional
from datetime import datetime, timedelta
from pydantic import BaseModel

from backend.app.database import get_db
from backend.app.dependencies.auth import get_current_user
from backend.app.models.user import User
from backend.app.models.job import Job
from backend.app.models.application import Application
from backend.app.models.resume import Resume
from fastapi.responses import Response
from backend.app.services.notification_service import send_application_confirmation

router = APIRouter(tags=["HR"])


from backend.app.dependencies.roles import require_hr, is_owner  # noqa: F401  (kept for existing imports)
from backend.app.services.workspace import Member, job_for, member_for, require_permission, visible_jobs


class HRJobPost(BaseModel):
    title: str
    company: str
    location: str
    description: str
    salary_range: Optional[str] = None
    work_type: Optional[str] = "remote"
    category: Optional[str] = "Software Engineer"
    url: Optional[str] = None  # Application URL / company careers page
    application_form: Optional[dict] = None  # what applicants are asked (jobs without url only)
    department_id: Optional[int] = None
    office_id: Optional[int] = None
    employment_type: Optional[str] = None     # Full-time | Part-time | Contract | Internship | Temporary
    openings: Optional[int] = None
    status: Optional[str] = "open"            # draft | open


class HRJobUpdate(BaseModel):
    """Edit an employer job: only the fields sent are changed."""
    title: Optional[str] = None
    location: Optional[str] = None
    description: Optional[str] = None
    salary_range: Optional[str] = None
    work_type: Optional[str] = None
    category: Optional[str] = None
    department_id: Optional[int] = None
    office_id: Optional[int] = None
    employment_type: Optional[str] = None
    openings: Optional[int] = None
    status: Optional[str] = None              # draft | open | closed


def _job_fields(db: Session, member: "Member", body) -> dict:
    """Validated organisation fields from a post or edit (department, office, type, openings, status)."""
    from backend.app.models.company import EMPLOYMENT_TYPES, JOB_STATUSES, Department, Office
    out = {}
    sent = body.model_fields_set
    for field, model in (('department_id', Department), ('office_id', Office)):
        if field in sent:
            value = getattr(body, field)
            if value is not None and not db.query(model).filter(model.id == value, model.company_id == member.company.id).first():
                raise HTTPException(400, f'Choose a {"department" if model is Department else "office"} from your company settings.')
            out[field] = value
    if 'employment_type' in sent:
        value = body.employment_type
        if value is not None and value not in EMPLOYMENT_TYPES:
            raise HTTPException(400, f'Employment type must be one of: {", ".join(EMPLOYMENT_TYPES)}.')
        out['employment_type'] = value
    if 'openings' in sent:
        value = body.openings
        if value is not None and not 1 <= value <= 999:
            raise HTTPException(400, 'Openings must be between 1 and 999.')
        out['openings'] = value
    if 'status' in sent and body.status is not None:
        if body.status not in JOB_STATUSES:
            raise HTTPException(400, 'Status must be draft, open or closed.')
        out['job_status'] = body.status
    return out


def _checked_form(raw):
    from backend.app.services.application_form import normalize_form
    try:
        return normalize_form(raw)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/jobs")
def post_job(
    job: HRJobPost,
    db: Session = Depends(get_db),
    member: Member = Depends(require_permission('post_jobs'))
):
    """HR posts a new job — appears immediately in the job feed.

    One active posting per role per company: a repeat is refused, and a
    scraped copy of the same role is closed so candidates see the employer's own."""
    from backend.app.utils.global_scraper import _keyed, dedupe_key
    hr_user = member.user
    fields = _job_fields(db, member, job)
    if fields.get('job_status') == 'closed':
        raise HTTPException(400, 'A new job can be saved as a draft or opened, not closed.')
    form = _checked_form(job.application_form)
    company = job.company or member.company.name or hr_user.company_name or "Company"
    key = dedupe_key(job.title, company, job.location)
    if _keyed(key):
        from sqlalchemy import or_
        # Rows saved before keys existed have none until the next clean-up: compare those by recomputing.
        candidates = db.query(Job).filter(Job.is_active == True,  # noqa: E712
                                          or_(Job.dedupe_key == key, Job.dedupe_key.is_(None))).all()
        twins = [t for t in candidates if (t.dedupe_key or dedupe_key(t.title, t.company, t.location)) == key]
        if any(t.posted_by_hr for t in twins):
            raise HTTPException(409, "This role is already posted for this company. Edit or close the existing "
                                     "posting instead of creating a duplicate.")
        for twin in twins:
            twin.is_active = False
    new_job = Job(
        title=job.title,
        company=company,
        dedupe_key=key,
        location=job.location,
        description=job.description,
        salary_range=job.salary_range,
        work_type=job.work_type,
        category=job.category,
        url=job.url,
        application_form=form,
        source="HR Posted",
        posted_by_hr=True,
        hr_user_id=hr_user.id,
        company_id=member.company.id,
        scraped_at=datetime.utcnow(),
        **{'job_status': 'open', **fields},
    )
    new_job.is_active = new_job.job_status == 'open'     # drafts are not on the job board
    db.add(new_job)
    db.commit()
    db.refresh(new_job)
    from backend.app.services.job_plan import ensure_plan
    ensure_plan(db, new_job, member.company)
    return {"message": "Job posted successfully", "job_id": new_job.id, "job": new_job}


@router.get("/jobs")
def my_posted_jobs(
    db: Session = Depends(get_db),
    member: Member = Depends(member_for)
):
    """The company's jobs this person can see (hiring-team jobs only for hiring managers and interviewers),
    each with its department, office, status and how many active applicants sit in each stage."""
    from backend.app.models.company import Department, Office
    from backend.app.services.application_form import form_of
    from backend.app.services.job_plan import counts, ensure_plan
    jobs = visible_jobs(db, member).order_by(Job.scraped_at.desc()).all()
    plans = {j.id: ensure_plan(db, j, member.company) for j in jobs}
    per_stage = counts(db, list(plans))
    names = {}
    for model in (Department, Office):
        names[model] = dict(db.query(model.id, model.name).filter(model.company_id == member.company.id).all())
    return [{**{c.name: getattr(j, c.name) for c in Job.__table__.columns}, "application_form": form_of(j),
             "department": names[Department].get(j.department_id), "office": names[Office].get(j.office_id),
             "pipeline": [{"id": s.id, "name": s.name, "kind": s.kind, "count": per_stage.get(j.id, {}).get(s.id, 0)}
                          for s in plans[j.id]]}
            for j in jobs]


@router.put("/jobs/{job_id}")
def update_job(job_id: int, body: HRJobUpdate, db: Session = Depends(get_db),
               member: Member = Depends(require_permission('post_jobs'))):
    """Edit a job's details or status. Only "open" jobs are on the job board and accept applications;
    closing keeps every applicant in the pipeline."""
    job = job_for(db, member, job_id)
    if not job.posted_by_hr:
        raise HTTPException(404, 'Job not found')
    from backend.app.services.job_plan import ensure_plan
    ensure_plan(db, job, member.company)
    for field in ('title', 'location', 'description', 'salary_range', 'work_type', 'category'):
        if field in body.model_fields_set:
            value = getattr(body, field)
            if field in ('title', 'location', 'description') and not (value or '').strip():
                raise HTTPException(400, f'{field.capitalize()} can’t be empty.')
            setattr(job, field, value.strip() if isinstance(value, str) else value)
    for field, value in _job_fields(db, member, body).items():
        setattr(job, field, value)
    job.is_active = job.job_status == 'open'
    db.commit()
    return {"id": job.id, "job_status": job.job_status, "is_active": job.is_active}


@router.put("/jobs/{job_id}/application-form")
def update_application_form(job_id: int, payload: dict, db: Session = Depends(get_db),
                            member: Member = Depends(require_permission('post_jobs'))):
    """Change what applicants are asked. Applications already sent keep the answers they were sent with."""
    job = job_for(db, member, job_id)
    job.application_form = _checked_form(payload)
    db.commit()
    return {"application_form": job.application_form}


@router.delete("/jobs/{job_id}")
def delete_my_job(
    job_id: int,
    db: Session = Depends(get_db),
    member: Member = Depends(require_permission('post_jobs'))
):
    job = job_for(db, member, job_id)
    db.delete(job)
    db.commit()
    return {"message": "Job deleted"}


@router.get("/jobs/{job_id}/applications")
def job_applications(
    job_id: int,
    db: Session = Depends(get_db),
    member: Member = Depends(member_for)
):
    """See all applicants for a specific job."""
    job = job_for(db, member, job_id)
    from backend.app.services.job_plan import ensure_plan
    stage_names = {st.id: st.name for st in ensure_plan(db, job, member.company)}

    apps = db.query(Application).filter(
        Application.job_id == job_id
    ).order_by(Application.created_at.desc()).all()
    from backend.app.routes.hr_pipeline import application_view
    from backend.app.services import interviews as iv
    if iv.only_own_interviews(member):     # Interviewers see only the people they interview
        mine = iv.application_ids_for_interviewer(db, member.user.id, job.id)
        apps = [a for a in apps if a.id in mine]
    interview_info = _interview_info(db, member, [a.id for a in apps], stage_names)
    offer_info = {} if iv.only_own_interviews(member) else _offer_info(db, [a.id for a in apps])
    ai_info = _ai_interview_info(db, [a.id for a in apps])
    now = datetime.utcnow()

    return [
        {
            "application_id": a.id,
            "resume_available": a.resume_id is not None and a.submission_method == "baalebos",
            "applicant_name": (a.applicant_details or {}).get("full_name") or (a.user.full_name if a.user else "Unknown"),
            "applicant_email": a.user.email if a.user else "Unknown",
            "applicant_country": (a.applicant_details or {}).get("country") or (a.user.country if a.user else None),
            "career_track": a.user.career_track if a.user else None,
            "ats_score": a.ats_score,
            # How well an ATS reads the resume sent (None for external or older applications).
            "readability": a.readability,
            "status": a.status,
            "stage_id": a.stage_id,
            "stage": stage_names.get(a.stage_id),
            "applied_at": a.created_at,
            # What the candidate sent on Baalebos (None for older or external applications).
            "details": a.applicant_details,
            "answers": a.answers or [],
            # Must-have answers, requirement breakdown and decline details (ATS screening).
            **application_view(a, now),
            # Next interview and scorecard summary (hidden until this person submitted their own).
            **interview_info.get(a.id, {'next_interview': None, 'scorecards': None}),
            # The latest offer's version and status (interviewers do not see offers).
            "offer": offer_info.get(a.id),
            # The latest written AI interview's status (no score: there is none).
            "ai_interview": ai_info.get(a.id),
        }
        for a in apps
    ]


def _ai_interview_info(db: Session, app_ids: list[int]) -> dict:
    from backend.app.models.ai_interview import AiInterview
    from backend.app.services import ai_interviews as ai
    out = {}
    for row in (db.query(AiInterview).filter(AiInterview.application_id.in_(app_ids or [-1]))
                .order_by(AiInterview.sent_at.desc(), AiInterview.id.desc())):
        if row.application_id not in out:
            status = ai.status_of(row)
            out[row.application_id] = {'id': row.id, 'status': status, 'label': ai.STATUS_LABELS.get(status, status)}
    return out


def _offer_info(db: Session, app_ids: list[int]) -> dict:
    from backend.app.models.offer import Offer
    from backend.app.services import offers as of
    out = {}
    for offer in (db.query(Offer).filter(Offer.application_id.in_(app_ids or [-1]))
                  .order_by(Offer.version.desc(), Offer.id.desc())):
        if offer.application_id not in out:
            status = of.status_of(offer)
            out[offer.application_id] = {'id': offer.id, 'version': offer.version, 'status': status,
                                         'label': of.STATUS_LABELS.get(status, status)}
    return out


def _interview_info(db: Session, member: Member, app_ids: list[int], stage_names: dict) -> dict:
    from backend.app.models.interview import Interview, InterviewPanelist, Scorecard
    from backend.app.services import interviews as iv
    if not app_ids:
        return {}
    rows = db.query(Interview).filter(Interview.application_id.in_(app_ids)).order_by(Interview.starts_at).all()
    if iv.only_own_interviews(member):
        mine = iv.interview_ids_for(db, member.user.id)
        rows = [r for r in rows if r.id in mine]
    panel_counts: dict[int, int] = {}
    for interview_id, in db.query(InterviewPanelist.interview_id).filter(
            InterviewPanelist.interview_id.in_([r.id for r in rows if r.status == 'scheduled'] or [-1])):
        panel_counts[interview_id] = panel_counts.get(interview_id, 0) + 1
    cards: dict[int, list] = {}
    for card in db.query(Scorecard).filter(Scorecard.application_id.in_(app_ids)):
        cards.setdefault(card.application_id, []).append(card)
    readable = iv.visible_application_ids(db, member, app_ids)
    now = datetime.utcnow()
    out = {}
    for app_id in app_ids:
        mine = [r for r in rows if r.application_id == app_id]
        upcoming = [r for r in mine if r.status == 'scheduled' and r.starts_at >= now - timedelta(hours=2)]
        nxt = upcoming[0] if upcoming else None
        expected = sum(panel_counts.get(r.id, 0) for r in mine if r.status == 'scheduled')
        got = cards.get(app_id, [])
        out[app_id] = {
            'next_interview': {'id': nxt.id, 'stage': stage_names.get(nxt.stage_id) or 'Interview', 'when': iv.when_text(nxt),
                               'starts_at': nxt.starts_at.isoformat() + 'Z', 'location_kind': nxt.location_kind} if nxt else None,
            'interview_count': len([r for r in mine if r.status == 'scheduled']),
            'scorecards': (iv.summary(got, expected) if app_id in readable else
                           {'submitted': len(got), 'expected': expected, 'hidden': True}) if (got or expected) else None,
        }
    return out


@router.get('/applications/{application_id}/resume')
def applicant_resume(application_id: int, db: Session = Depends(get_db), member: Member = Depends(member_for)):
    application = db.query(Application).filter(Application.id == application_id).first()
    if not application or not application.job or application.submission_method != 'baalebos':
        raise HTTPException(404, 'Application not found')
    _application_job(db, member, application)
    from backend.app.services import interviews as iv
    if iv.only_own_interviews(member) and application.id not in iv.application_ids_for_interviewer(db, member.user.id):
        raise HTTPException(404, 'Application not found')
    resume = db.query(Resume).filter(Resume.id == application.resume_id,
                                     Resume.owner_id == application.user_id).first()
    if not resume:
        raise HTTPException(404, 'Resume not found')
    from backend.app.services.resume_storage import load_pdf
    return Response(load_pdf(resume), media_type='application/pdf', headers={
        'Content-Disposition': 'inline; filename="Applicant_Resume.pdf"', 'Cache-Control': 'private, no-store'})


@router.patch("/applications/{application_id}/status")
def update_application_status(
    application_id: int,
    new_status: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    member: Member = Depends(require_permission('move_candidates'))
):
    """HR updates application status — notifies the applicant."""
    valid_statuses = ["pending", "reviewed", "interview", "rejected", "offer"]
    if new_status not in valid_statuses:
        raise HTTPException(status_code=400, detail=f"Status must be one of: {valid_statuses}")

    app = db.query(Application).filter(Application.id == application_id).first()
    if not app:
        raise HTTPException(status_code=404, detail="Application not found")

    job = _application_job(db, member, app)
    from backend.app.services.job_plan import ensure_plan, stage_for_status
    from backend.app.services import screening
    plan = ensure_plan(db, job, member.company)
    if new_status == "rejected" and app.status != "rejected":
        screening.decline(app, by=member.user.id, reason="manual", template=None)   # no email from this endpoint
    elif new_status != "rejected" and app.status == "rejected":
        screening.reactivate(app, by=member.user.id, status=new_status)
    else:
        app.status = new_status
    app.stage_id = stage_for_status(plan, new_status, app.stage_id)
    db.commit()

    # Notify applicant
    if app.user and new_status in ("interview", "offer"):
        background_tasks.add_task(
            send_application_confirmation,
            to_email=app.user.email,
            full_name=app.user.full_name or app.user.email,
            job_title=f"Status Update: {new_status.upper()} — {app.job.title if app.job else 'Role'}",
            company=app.job.company if app.job else "the company"
        )

    return {"message": f"Status updated to {new_status}", "application_id": application_id}


@router.get("/dashboard")
def hr_dashboard(
    db: Session = Depends(get_db),
    member: Member = Depends(member_for)
):
    """HR dashboard stats (the jobs this person can see)."""
    my_jobs = visible_jobs(db, member).all()
    job_ids = [j.id for j in my_jobs]
    total_apps = db.query(Application).filter(Application.job_id.in_(job_ids)).count() if job_ids else 0
    interviews = db.query(Application).filter(
        Application.job_id.in_(job_ids),
        Application.status == "interview"
    ).count() if job_ids else 0

    return {
        "total_jobs_posted": len(my_jobs),
        # Jobs on the board and taking applications (drafts and closed jobs are not counted).
        "open_jobs": sum(1 for j in my_jobs if (j.job_status or ('open' if j.is_active else 'closed')) == 'open'),
        "total_applications": total_apps,
        "interviews_scheduled": interviews,
        "company": member.company.name,
    }


def _application_job(db: Session, member: Member, application: Application) -> Job:
    """The application's job if this person may see it; otherwise 404 (as for any unknown application)."""
    try:
        return job_for(db, member, application.job_id)
    except HTTPException:
        raise HTTPException(404, 'Application not found') from None
