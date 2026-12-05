from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from backend.app.database import get_db
from backend.app.dependencies.auth import get_current_user
from backend.app.models.application import Application
from backend.app.routes.jobs import apply_for_job, ApplicationRequest
router=APIRouter(tags=["Applications"])
@router.post("/apply/{job_id}")
def apply(job_id: int, payload: ApplicationRequest, db: Session=Depends(get_db), user=Depends(get_current_user)):
    return apply_for_job(job_id,payload,db,user)
@router.get("/")
def applications(db: Session=Depends(get_db), user=Depends(get_current_user)):
    # Only what the candidate should see: no employer notes, screening detail or pending declines.
    from backend.app.services.screening import candidate_status
    return [{"id": a.id, "user_id": a.user_id, "job_id": a.job_id, "status": candidate_status(a), "ats_score": a.ats_score,
             "created_at": a.created_at, "submission_method": a.submission_method}
            for a in db.query(Application).filter(Application.user_id==user.id).all()]
