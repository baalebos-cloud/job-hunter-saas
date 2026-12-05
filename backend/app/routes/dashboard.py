from fastapi import APIRouter, BackgroundTasks, HTTPException, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from typing import List

from backend.app.database import get_db, get_read_db
from backend.app.dependencies.auth import get_current_user  # FIX: was importing from wrong path
from backend.app.models.user import User
from backend.app.models.application import Application
from backend.app.services.dashboard_service import get_dashboard_stats
from backend.app.services.job_service import list_jobs, get_job
from backend.app.services.application_service import update_application_status

router = APIRouter(tags=["Dashboard"], dependencies=[Depends(get_current_user)])

# -----------------------------
# Dashboard analytics
# -----------------------------
@router.get("/stats")
def dashboard_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    try:
        apps = db.query(Application).filter(Application.user_id == current_user.id).all()
        stats = {"active_applications": len(apps), "interviews": sum(a.status == "interview" for a in apps), "offers": sum(a.status == "offer" for a in apps)}
        if not stats:
            return {"active_applications": 0, "interviews": 0, "offers": 0}
        return stats
    except Exception as e:
        raise HTTPException(status_code=500, detail="Error fetching dashboard stats")

# -----------------------------
# Jobs
# -----------------------------
@router.get("/jobs")
def get_all_jobs(db: Session = Depends(get_read_db)):
    return list_jobs(db)

@router.get("/jobs/{job_id}")
def job_detail(job_id: int, db: Session = Depends(get_read_db)):
    job = get_job(db, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job

# -----------------------------
# Applications
# -----------------------------
@router.get("/applied")
def list_applied_jobs(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    from sqlalchemy.orm import joinedload
    from backend.app.models.job import Job
    from backend.app.services.screening import candidate_status
    applications = db.query(Application).options(
        joinedload(Application.job)
    ).filter(
        Application.user_id == current_user.id
    ).order_by(Application.id.desc()).all()
    interviews = _candidate_interviews(db, [a.id for a in applications])
    offers = _candidate_offers(db, [a.id for a in applications])
    ai_interviews = _candidate_ai_interviews(db, applications)

    return [
        {
            "id": app.id,
            "job_id": app.job_id,
            "status": candidate_status(app),
            # Interviews the employer booked (upcoming, or cancelled ones still ahead).
            "interviews": interviews.get(app.id, []),
            # The latest offer the employer sent (drafts and approvals stay internal).
            "offer": offers.get(app.id),
            # The latest written AI interview the employer sent, if any.
            "ai_interview": ai_interviews.get(app.id),
            "ats_score": app.ats_score,
            "created_at": app.created_at,
            "submission_method": app.submission_method,
            "job_snapshot": app.job_snapshot,
            "job": {
                "id": app.job.id,
                "title": app.job.title,
                "company": app.job.company,
                "location": app.job.location,
                "salary_range": app.job.salary_range,
                "description": app.job.description,
                "category": app.job.category,
                "url": app.job.url,
                "source": app.job.source,
            } if app.job else None
        }
        for app in applications
    ]


def _candidate_interviews(db: Session, app_ids: list[int]) -> dict[int, list[dict]]:
    from datetime import datetime, timedelta
    from backend.app.models.company import InterviewStage
    from backend.app.models.interview import Interview
    from backend.app.models.user import User as Person
    from backend.app.services import interviews as iv
    if not app_ids:
        return {}
    now = datetime.utcnow()
    rows = (db.query(Interview).filter(Interview.application_id.in_(app_ids), Interview.starts_at >= now - timedelta(hours=12))
            .order_by(Interview.starts_at).all())
    stages = {s.id: s.name for s in db.query(InterviewStage).filter(InterviewStage.id.in_({r.stage_id for r in rows} or {-1}))}
    out: dict[int, list[dict]] = {}
    for r in rows:
        names = [((p.full_name or '').split() or [''])[0] for p in
                 (db.get(Person, uid) for uid in iv.panel_ids(r.id, db)) if p and (p.full_name or '').strip()]
        out.setdefault(r.application_id, []).append({
            'stage': stages.get(r.stage_id, 'Interview'), 'when': iv.when_text(r), 'starts_at': r.starts_at.isoformat() + 'Z',
            'duration_minutes': r.duration_minutes, 'location_kind': r.location_kind,
            'location': r.location, 'message': r.message, 'status': r.status, 'with': names})
    return out


def _candidate_offers(db: Session, app_ids: list[int]) -> dict[int, dict]:
    from backend.app.models.offer import Offer
    from backend.app.services import offers as of
    if not app_ids:
        return {}
    out: dict[int, dict] = {}
    rows = (db.query(Offer).filter(Offer.application_id.in_(app_ids), Offer.status.in_(of.VISIBLE_TO_CANDIDATE))
            .order_by(Offer.version.desc(), Offer.id.desc()).all())
    for offer in rows:
        out.setdefault(offer.application_id, of.candidate_view(offer))
    return out


def _candidate_ai_interviews(db: Session, applications) -> dict[int, dict]:
    from backend.app.models.ai_interview import AiInterview
    from backend.app.services import ai_interviews as ai
    jobs = {a.id: a.job for a in applications}
    if not jobs:
        return {}
    out: dict[int, dict] = {}
    for row in (db.query(AiInterview).filter(AiInterview.application_id.in_(list(jobs)))
                .order_by(AiInterview.sent_at.desc(), AiInterview.id.desc()).all()):
        out.setdefault(row.application_id, ai.candidate_view(row, jobs.get(row.application_id)))
    return out


class OfferResponse(BaseModel):
    decision: str = Field(..., pattern="^(accept|decline)$")
    note: str | None = Field(None, max_length=1000)


@router.post("/offers/{offer_id}/respond")
def respond_to_offer(offer_id: int, body: OfferResponse, background_tasks: BackgroundTasks,
                     db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """The candidate accepts or declines an offer they were sent. Accepting marks them Hired."""
    from datetime import datetime
    from backend.app.models.offer import Offer
    from backend.app.services import offers as of
    from backend.app.services import screening
    from backend.app.utils.sanitize import sanitize_untrusted_text
    offer = db.get(Offer, offer_id)
    app = db.get(Application, offer.application_id) if offer else None
    if not offer or not app or app.user_id != current_user.id or offer.status not in (*of.VISIBLE_TO_CANDIDATE, "revised"):
        raise HTTPException(404, "Offer not found")
    if offer.status == "revised":
        raise HTTPException(400, "This offer was replaced by a newer version. Respond to the latest one.")
    if of.is_expired(offer):
        raise HTTPException(400, "This offer has expired. Contact the employer if you are still interested.")
    if offer.status != "sent":
        raise HTTPException(400, "This offer can no longer be answered.")
    now = datetime.utcnow()
    offer.responded_at = now
    if body.decision == "accept":
        offer.status = "accepted"
        app.status = "hired"
        # Any newer draft for this candidate is no longer needed.
        for other in db.query(Offer).filter(Offer.application_id == app.id, Offer.id != offer.id,
                                            Offer.status.in_(("draft", "awaiting_approval"))):
            other.status, other.closed_at = "withdrawn", now
        screening.log(app, "offer_accepted", current_user.id, offer_version=offer.version)
    else:
        offer.status = "declined"
        offer.response_note = sanitize_untrusted_text(body.note or "")[:1000].strip() or None
        screening.log(app, "offer_declined", current_user.id, offer_version=offer.version)
    db.commit()
    background_tasks.add_task(_notify_offer_team, offer.id, offer.status)
    return {"offer": of.candidate_view(offer), "status": screening.candidate_status(app)}


# -----------------------------
# Written AI interviews (services/ai_interviews.py)
# -----------------------------
class AiStart(BaseModel):
    consent: bool


class AiAnswer(BaseModel):
    answer: str = Field(..., max_length=8000)


def _my_ai_interview(db: Session, ai_id: int, user: User, lock: bool = False):
    from backend.app.models.ai_interview import AiInterview
    query = db.query(AiInterview).filter(AiInterview.id == ai_id)
    row = (query.with_for_update() if lock else query).first()
    app = db.get(Application, row.application_id) if row else None
    if not row or not app or app.user_id != user.id:
        raise HTTPException(404, "Interview not found")
    return row, app


def _ai_open(row) -> None:
    from backend.app.services import ai_interviews as ai
    status_now = ai.status_of(row)
    if status_now == "expired":
        raise HTTPException(400, "The deadline for this interview has passed. Contact the employer if you are still interested.")
    if status_now not in ai.OPEN_STATUSES:
        raise HTTPException(400, "This interview is closed.")


@router.get("/ai-interviews/{ai_id}")
def my_ai_interview(ai_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    from backend.app.services import ai_interviews as ai
    row, app = _my_ai_interview(db, ai_id, current_user)
    return ai.candidate_view(row, app.job)


@router.post("/ai-interviews/{ai_id}/start")
def start_ai_interview(ai_id: int, body: AiStart, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """The candidate has read how AI is used and chooses to go ahead."""
    from datetime import datetime
    from backend.app.services import ai_interviews as ai
    from backend.app.services import screening
    if not body.consent:
        raise HTTPException(400, "Confirm you have read how this interview works, or choose to speak with a person.")
    row, app = _my_ai_interview(db, ai_id, current_user, lock=True)
    _ai_open(row)
    if row.status == "sent":
        row.status, row.consent_at = "in_progress", datetime.utcnow()
        screening.log(app, "ai_interview_started", current_user.id)
        db.commit()
    return ai.candidate_view(row, app.job)


@router.post("/ai-interviews/{ai_id}/answer")
def answer_ai_interview(ai_id: int, body: AiAnswer, background_tasks: BackgroundTasks,
                        db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Save the answer to the current question. Returns the next step (maybe an AI follow-up)."""
    from datetime import datetime
    from backend.app.services import ai_interviews as ai
    from backend.app.services import screening
    row, app = _my_ai_interview(db, ai_id, current_user, lock=True)
    _ai_open(row)
    if row.status != "in_progress":
        raise HTTPException(400, "Start the interview first.")
    try:
        step = ai.record_answer(row, body.answer)
    except ai.AiInterviewError as exc:
        raise HTTPException(400, str(exc)) from None
    if step is None:
        row.status, row.completed_at, row.summary_status = "completed", datetime.utcnow(), "pending"
        screening.log(app, "ai_interview_completed", current_user.id)
    db.commit()
    if step is None:
        background_tasks.add_task(_ai_after_finish, row.id)
    return ai.candidate_view(row, app.job)


class AiOptOut(BaseModel):
    confirm: bool = True


@router.post("/ai-interviews/{ai_id}/opt-out")
def opt_out_ai_interview(ai_id: int, body: AiOptOut, background_tasks: BackgroundTasks,
                         db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """The candidate asks to speak with a person instead. Their answers so far are deleted."""
    from datetime import datetime
    from backend.app.services import ai_interviews as ai
    from backend.app.services import screening
    row, app = _my_ai_interview(db, ai_id, current_user, lock=True)
    _ai_open(row)
    now = datetime.utcnow()
    row.status, row.opted_out_at, row.closed_at, row.answers = "opted_out", now, now, []
    screening.log(app, "ai_interview_opted_out", current_user.id)
    db.commit()
    background_tasks.add_task(_ai_notify, row.id, "opted_out")
    return ai.candidate_view(row, app.job)


def _ai_notify(ai_id: int, kind: str) -> None:
    from backend.app.database import SessionLocal
    from backend.app.services import ai_interviews as ai
    db = SessionLocal()
    try:
        ai.notify(db, ai_id, kind)
    finally:
        db.close()


def _ai_after_finish(ai_id: int) -> None:
    from backend.app.database import SessionLocal
    from backend.app.services import ai_interviews as ai
    db = SessionLocal()
    try:
        ai.build_summary(db, ai_id)
        ai.notify(db, ai_id, "completed")
    finally:
        db.close()


def _notify_offer_team(offer_id: int, kind: str) -> None:
    from backend.app.database import SessionLocal
    from backend.app.services import offers as of
    db = SessionLocal()
    try:
        of.notify(db, offer_id, kind)
    finally:
        db.close()


@router.delete("/applied/{application_id}")
def delete_application(
    application_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    FIX: New endpoint — frontend's onDelete handler calls DELETE /dashboard/applied/{id}.
    This was completely missing from the backend, so the delete button did nothing end-to-end.
    """
    application = db.query(Application).filter(
        Application.id == application_id,
        Application.user_id == current_user.id  # Security: users can only delete their own
    ).first()

    if not application:
        raise HTTPException(
            status_code=404,
            detail="Application not found or you don't have permission to delete it"
        )

    from backend.app.models.ai_interview import AiInterview
    # Written interview answers go with the application (the database cascade does this too).
    db.query(AiInterview).filter(AiInterview.application_id == application.id).delete(synchronize_session=False)
    db.delete(application)
    db.commit()
    return {"message": "Application deleted successfully", "id": application_id}


@router.post("/jobs/{job_id}/status")
def set_application_status(
    job_id: int,
    status_update: str,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    app = db.query(Application).filter(Application.id == job_id, Application.user_id == current_user.id).first()
    if not app or app.submission_method != "external_handoff" or status_update != "submitted_external":
        raise HTTPException(400, "Only your external submission can be confirmed")
    result = update_application_status(db, job_id, status_update)
    if not result:
        raise HTTPException(status_code=400, detail="Failed to update status")
    return {"message": "Status updated", "job_id": job_id, "new_status": status_update}
