# =============================================================================
# backend/app/routes/jobs.py
#  1. ATS score calculated at apply time from existing resume analysis_data
#  2. apply endpoint returns job_url so frontend opens the real job page
#  3. HR message: honest labelling — saved internally + copied to user's email
#  4. Removed duplicate imports
# =============================================================================
from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks
from sqlalchemy.orm import Session
from sqlalchemy import or_
from typing import List, Optional
from datetime import datetime, timedelta
from pydantic import BaseModel, Field
import json

from backend.app.database import get_db, get_read_db
from backend.app.models.job import Job
from backend.app.models.user import User, OutreachMessage
from backend.app.models.resume import Resume
from backend.app.models.application import Application
from backend.app.schemas.job import JobCreate, JobResponse
from backend.app.dependencies.auth import get_current_user
from backend.app.services.notification_service import send_application_confirmation
from backend.app.services.job_automation import enqueue_application, dispatch_pending
from backend.app.dependencies.roles import require_hr

router = APIRouter(tags=["Jobs"])

# Countries that accept "Remote" / "Worldwide" jobs since no local boards exist
REMOTE_ACCEPTING = {
    "nigeria", "ghana", "kenya", "south africa", "ethiopia", "tanzania", "uganda",
    "rwanda", "senegal", "ivory coast", "cameroon", "zimbabwe", "zambia",
    "mozambique", "morocco", "tunisia", "algeria", "egypt",
    "india", "pakistan", "bangladesh", "sri lanka", "philippines", "vietnam",
    "indonesia", "thailand", "malaysia",
    "brazil", "argentina", "colombia", "chile", "peru", "mexico",
    "jamaica", "trinidad and tobago",
}

FRESHNESS_DAYS = 3


class HRMessageRequest(BaseModel):
    message: str


def _apply_country_filter(q, country: str):
    if not country or country.lower() in ("all", "worldwide", "global"):
        return q
    # Generic 'remote' is not evidence of eligibility in a specific country.
    return q.filter(or_(Job.location.ilike(f"%{country.strip()}%"),
                        Job.location.ilike("%worldwide%"), Job.location.ilike("%anywhere%")))


def _plain(text) -> str:
    """Job text as the tailoring pipeline stores it: markup removed, spacing collapsed."""
    from backend.app.utils.sanitize import sanitize_untrusted_text
    return " ".join(sanitize_untrusted_text(text or "").split())


def tailored_for(resume, job) -> bool:
    """Was this resume tailored for this job? A resume started from the job
    records its id; one made from a pasted description must match the job's text
    (compared after the same clean-up the pipeline applies, so HTML in a scraped
    posting no longer makes a correctly tailored resume look like a mismatch)."""
    analysis = (resume.analysis_data if resume else None) or {}
    if analysis.get('job_id') not in (None, ''):
        try:
            return int(analysis['job_id']) == job.id
        except (TypeError, ValueError):
            return False
    stored = analysis.get('job_description')
    return bool(stored) and bool(job.description) and _plain(stored) == _plain(job.description)


def _compute_ats_score(resume, job):
    if not resume or not resume.analysis_data or not tailored_for(resume, job):
        return None
    return resume.analysis_data.get('overall_score')


@router.get("/", response_model=List[JobResponse])
def list_jobs(
    country: Optional[str]  = Query(None),
    search:  Optional[str]  = Query(None),
    work_type: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_read_db)
):
    cutoff = datetime.utcnow() - timedelta(days=FRESHNESS_DAYS)
    q = db.query(Job).filter(Job.is_active == True, or_(Job.posted_by_hr.is_(True), Job.scraped_at >= cutoff, Job.scraped_at.is_(None)))
    q = _apply_country_filter(q, country or "")
    if work_type and work_type.lower() != "all":
        q = q.filter(Job.work_type == work_type.lower())
    if search:
        kw = f"%{search}%"
        q = q.filter(or_(
            Job.title.ilike(kw), Job.company.ilike(kw),
            Job.description.ilike(kw), Job.category.ilike(kw),
        ))
    return q.order_by(Job.scraped_at.desc(), Job.id.desc()).offset(offset).limit(limit).all()


@router.get("/search", response_model=List[JobResponse])
def search_jobs(
    q: str = Query(..., min_length=1),
    country: Optional[str] = Query(None),
    db: Session = Depends(get_read_db)
):
    cutoff = datetime.utcnow() - timedelta(days=FRESHNESS_DAYS)
    kw = f"%{q}%"
    query = db.query(Job).filter(
        Job.is_active == True,
        or_(Job.posted_by_hr.is_(True), Job.scraped_at >= cutoff, Job.scraped_at.is_(None)),
        or_(
            Job.title.ilike(kw), Job.company.ilike(kw),
            Job.description.ilike(kw), Job.category.ilike(kw),
        )
    )
    query = _apply_country_filter(query, country or "")
    return query.order_by(Job.scraped_at.desc(), Job.id.desc()).limit(50).all()


@router.get("/matched", response_model=List[JobResponse])
def matched_jobs(
    job_title: Optional[str] = Query(None),
    country:   Optional[str] = Query(None),
    limit: int = Query(6, ge=1, le=20),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    track        = current_user.career_track or job_title or ""
    user_country = country or current_user.country or ""
    cutoff       = datetime.utcnow() - timedelta(days=FRESHNESS_DAYS)
    q = db.query(Job).filter(Job.is_active == True, or_(Job.posted_by_hr.is_(True), Job.scraped_at >= cutoff, Job.scraped_at.is_(None)))
    q = _apply_country_filter(q, user_country)

    if track:
        jobs = q.filter(Job.category.ilike(f"%{track}%")).order_by(Job.id.desc()).limit(limit).all()
        if len(jobs) < limit:
            seen_ids = {j.id for j in jobs}
            for kw in track.split()[:3]:
                extra = q.filter(Job.title.ilike(f"%{kw}%")).order_by(Job.id.desc()).limit(limit).all()
                jobs += [j for j in extra if j.id not in seen_ids]
                seen_ids.update(j.id for j in extra)
                if len(jobs) >= limit:
                    break
        jobs = jobs[:limit]
    else:
        jobs = q.order_by(Job.id.desc()).limit(limit).all()
    return jobs


@router.post("/", response_model=JobResponse)
def create_job(
    job: JobCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    from backend.app.dependencies.roles import require_hr
    require_hr(current_user)
    new_job = Job(
        title=job.title, company=job.company,
        location=job.location, description=job.description,
        user_id=current_user.id, hr_user_id=current_user.id,
        posted_by_hr=True, source='HR Posted'
    )
    db.add(new_job)
    db.commit()
    db.refresh(new_job)
    return new_job


@router.get("/{job_id}/my-resumes")
def my_resumes_for_job(job_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """The candidate's finished resumes tailored for this job, newest first: the only ones that can be attached."""
    job = db.query(Job).filter(Job.id == job_id, Job.is_active == True).first()  # noqa: E712
    if not job:
        raise HTTPException(404, "Active job not found")
    return {'items': _tailored_items(db, current_user, job), 'internal': bool(job.posted_by_hr and not job.url)}


# ── FIX 1 & 2: Apply endpoint — real ATS score + returns job URL ──────────────
class ApplicationRequest(BaseModel):
    resume_id: Optional[str] = None
    # Jobs posted on Baalebos: the employer's application form.
    details: Optional[dict] = None
    answers: Optional[dict] = None
    consent: bool = False
    save_to_profile: bool = False
    # Where the candidate came from: the utm_source tag or referring site the dashboard saw.
    # "" = no tag or referrer; omitted (older clients) = not recorded.
    source: Optional[str] = Field(None, max_length=200)


def _tailored_items(db, user, job):
    rows = (db.query(Resume).filter(Resume.owner_id == user.id, Resume.status == 'completed',
                                    Resume.filename.like('optimized_%'))
            .order_by(Resume.created_at.desc(), Resume.id.desc()).limit(100).all())
    items = []
    for record in rows:
        if not tailored_for(record, job):
            continue
        analysis = record.analysis_data or {}
        scores = analysis.get('scores') or {}
        items.append({'task_id': record.filename[len('optimized_'):-len('.pdf')],
                      'job_title': analysis.get('job_title') or job.title,
                      'created_at': record.created_at.isoformat() + 'Z' if record.created_at else None,
                      'score': scores.get('after', analysis.get('overall_score'))})
    return items[:10]


@router.get("/{job_id}/application-form")
def application_form(job_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Everything the candidate needs to apply on Baalebos: the employer's questions,
    their profile details to start from, and the resumes tailored for this job."""
    from backend.app.services.application_form import fields_for, form_of, prefill
    job = db.query(Job).filter(Job.id == job_id, Job.is_active == True).first()  # noqa: E712
    if not job:
        raise HTTPException(404, "Active job not found")
    existing = db.query(Application).filter(Application.user_id == current_user.id, Application.job_id == job_id).first()
    internal = bool(job.posted_by_hr and not job.url)
    return {'job': {'id': job.id, 'title': job.title, 'company': job.company, 'location': job.location,
                    'work_type': job.work_type, 'url': job.url},
            'internal': internal,
            'fields': fields_for(form_of(job)) if internal else [],
            'profile': prefill(current_user),
            'resumes': _tailored_items(db, current_user, job),
            'already_applied': _seen_status(existing) if existing and existing.status not in ('pending', 'external_started') else None}


def _seen_status(app):
    from backend.app.services.screening import candidate_status
    return candidate_status(app)


@router.post("/{job_id}/apply")
def apply_for_job(job_id: int, payload: ApplicationRequest, background_tasks: BackgroundTasks, db: Session = Depends(get_db),
                  current_user: User = Depends(get_current_user)):
    job = db.query(Job).filter(Job.id == job_id, Job.is_active == True).first()
    if not job:
        raise HTTPException(404, "Active job not found")
    selected = None
    if payload.resume_id:
        selected = db.query(Resume).filter(Resume.filename == f"optimized_{payload.resume_id}.pdf", Resume.owner_id == current_user.id).first()
        if not selected: raise HTTPException(404, "Resume not found")
        if selected.status != 'completed':
            raise HTTPException(409, "This resume is still being prepared. Try again once it is ready.")
        if not tailored_for(selected, job):
            raise HTTPException(409, "Tailor the selected resume to this job description before attaching it.")
    internal = bool(job.posted_by_hr and not job.url)
    if internal and not selected:
        raise HTTPException(422, "Select a resume tailored to this vacancy before submitting.")
    details = snapshot = None
    if internal:
        from backend.app.services.application_form import FormError, form_of, validate_answers, validate_details
        errors = {}
        try:
            details = validate_details(payload.details, current_user.email)
        except FormError as exc:
            errors.update(exc.fields)
        try:
            snapshot = validate_answers(form_of(job), payload.answers)
        except FormError as exc:
            errors.update(exc.fields)
        if not payload.consent:
            errors['consent'] = f"Agree to share these details with {job.company or 'the employer'} to apply."
        if errors:
            raise HTTPException(422, {"message": "Some answers need attention before you can apply.", "fields": errors})
    if not internal and (not job.url or not job.url.startswith(('https://','http://'))):
        raise HTTPException(422, "No valid employer application link is available.")
    # Serialize this user's apply requests on PostgreSQL so rapid/repeated
    # submissions cannot create two applications and two notification events.
    db.query(User).filter(User.id == current_user.id).with_for_update().first()
    app = db.query(Application).filter(Application.user_id == current_user.id, Application.job_id == job_id).first()
    new_internal_submission = False
    if not app:
        app = Application(user_id=current_user.id, job_id=job_id)
        db.add(app)
    if app.status not in ('submitted_internal','reviewed','interview','offer','hired','rejected','submitted_external'):
        new_internal_submission = internal
        app.status = 'submitted_internal' if internal else 'external_started'
        app.resume_id = selected.id if selected else None
        app.job_snapshot = {"title":job.title,"company":job.company,"description":job.description,"url":job.url}
        app.submission_method = 'baalebos' if internal else 'external_handoff'
        if payload.source is not None:
            from backend.app.services.reports import clean_source
            app.source = clean_source(payload.source)
        app.ats_score = _compute_ats_score(selected,job)
        from backend.app.services.ats_check import summary as readability_summary
        app.readability = readability_summary((selected.analysis_data or {}).get('ats_check')) if selected else None
        if internal:
            app.applicant_details, app.answers = details, snapshot
            _screen(db, app, job, selected)
            if payload.save_to_profile:
                from backend.app.services.application_form import save_to_profile
                save_to_profile(current_user, details, snapshot)
    db.flush()
    if new_internal_submission:
        employer = db.query(User).filter(User.id == job.hr_user_id).first()
        if employer:
            try:
                require_hr(employer)
            except HTTPException:
                employer = None
        if employer and employer.email:
            enqueue_application(db, app, employer, job)
    db.commit(); db.refresh(app)
    if new_internal_submission:
        background_tasks.add_task(dispatch_pending, limit=1, only_event_id=f"baalebos-application-{app.id}")
        background_tasks.add_task(_confirm_to_candidate, details, job.title, job.company, snapshot)
    from backend.app.services.screening import candidate_status
    return {"application_id": app.id, "status": candidate_status(app), "job_url":job.url,
            "message": "Received by the employer on Baalebos." if internal else "Open the employer form to complete your application. Employer receipt is not yet confirmed."}


def _screen(db, app, job, resume):
    """Must-have answers and the requirement breakdown for the employer. Declines only on the
    candidate's own answers, only when the employer switched it on, with a 24-hour undo."""
    from backend.app.models.company import Company
    from backend.app.services import screening
    from backend.app.services.application_form import form_of
    form = form_of(job)
    app.screening = screening.evaluate(form, app.answers or [])
    app.requirements = screening.requirement_breakdown(resume.analysis_data if resume else None)
    screening.log(app, 'applied', app.user_id, must_haves_met=app.screening['passed'])
    if form.get('auto_decline') and not app.screening['passed']:
        company = db.get(Company, job.company_id) if job.company_id else None
        screening.decline(app, by=None, reason='knockout', template=screening.templates_of(company)[0],
                          delay=screening.UNDO_WINDOW)


def _confirm_to_candidate(details, title, company, snapshot):
    """Email the candidate a copy of what the employer received. Never raises."""
    from types import SimpleNamespace
    from backend.app.services.application_form import confirmation_email
    from backend.app.services.support import _deliver
    subject, body = confirmation_email(details, SimpleNamespace(title=title, company=company), snapshot or [])
    _deliver(details['email'], subject, body)


@router.patch("/{job_id}/application-status")
def confirm_external(job_id: int, new_status: str, db: Session=Depends(get_db), current_user=Depends(get_current_user)):
    app=db.query(Application).filter(Application.job_id==job_id,Application.user_id==current_user.id).first()
    if not app: raise HTTPException(404,"Application not found")
    if app.submission_method != 'external_handoff' or new_status != 'submitted_external':
        raise HTTPException(400,"Only user confirmation of external submission is supported.")
    app.status='submitted_external'; db.commit()
    return {"status":app.status,"confirmation_source":"user"}


# ── FIX 3 & 4: HR message — honest, saved internally + emailed to user ────────
@router.post("/{job_id}/message")
def send_hr_message(
    job_id: int,
    payload: HRMessageRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    HONEST BEHAVIOUR:
    - The message is saved to outreach_messages (internal record).
    - The application status is updated to 'messaged'.
    - The user receives the message in their own email so they can
      manually send it to HR via LinkedIn/email if they choose.
    - We do NOT pretend to email the actual HR/recruiter because
      we do not have their contact details from scraped jobs.
    """
    application = db.query(Application).filter(
        Application.user_id == current_user.id,
        Application.job_id  == job_id
    ).first()
    if not application:
        raise HTTPException(
            status_code=404,
            detail="Apply for this job first before sending a message."
        )

    job = db.query(Job).filter(Job.id == job_id).first()

    # Save outreach record
    record = OutreachMessage(
        user_id=current_user.id,
        application_id=application.id,
        message=payload.message,
        sent_at=datetime.utcnow(),
        delivered=False
    )
    db.add(record)
    # Drafting outreach does not change employer application status.
    db.commit()
    db.refresh(record)

    from backend.app.services.notification_service import send_email_notification
    background_tasks.add_task(send_email_notification, current_user.email,
                              "Your recruiter outreach draft", payload.message)

    return {
        "message":     "Message saved; a copy has been queued for your email. Use it to reach HR on LinkedIn or email.",
        "outreach_id": record.id,
        "sent_at":     record.sent_at,
        "note":        "Copy this message and send it directly to the recruiter via LinkedIn InMail or email.",
        "job_url":     job.url if job else None,
    }


@router.get("/{job_id}/messages")
def get_hr_messages(
    job_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    application = db.query(Application).filter(
        Application.user_id == current_user.id,
        Application.job_id  == job_id
    ).first()
    if not application:
        return []

    messages = db.query(OutreachMessage).filter(
        OutreachMessage.application_id == application.id
    ).order_by(OutreachMessage.sent_at.desc()).all()

    return [
        {
            "id":         m.id,
            "message":    m.message,
            "sent_at":    m.sent_at,
            "delivered":  m.delivered
        }
        for m in messages
    ]


@router.get('/detail/{job_id}', response_model=JobResponse)
def job_detail(job_id: int, db: Session=Depends(get_read_db)):
    job=db.query(Job).filter(Job.id==job_id,Job.is_active==True).first()
    if not job: raise HTTPException(404,'Job not found')
    return job
