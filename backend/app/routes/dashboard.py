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

    return [
        {
            "id": app.id,
            "job_id": app.job_id,
            "status": candidate_status(app),
            # Interviews the employer booked (upcoming, or cancelled ones still ahead).
            "interviews": interviews.get(app.id, []),
            # The latest offer the employer sent (drafts and approvals stay internal).
            "offer": offers.get(app.id),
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
