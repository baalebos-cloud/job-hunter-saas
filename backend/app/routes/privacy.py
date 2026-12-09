"""Data-subject rights endpoints (GDPR Art. 15 / 17 / 20)."""
import json

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from backend.app.core.rate_limit import hit
from backend.app.database import get_db
from backend.app.dependencies.auth import get_current_user
from backend.app.dependencies.roles import require_permission
from backend.app.models.user import User

router = APIRouter(tags=["Privacy"])


@router.get("/export")
def export_my_data(request: Request, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from backend.app.services.audit import record_event
    from backend.app.services.privacy import export_user_data
    allowed, retry = hit(f"dsar-export:{current_user.id}", 5, 3600)
    if not allowed:
        raise HTTPException(429, "Export limit reached. Please retry later.", headers={"Retry-After": str(retry)})
    bundle = export_user_data(db, current_user)
    record_event("privacy.export", actor=current_user, trace_id=getattr(request.state, "trace_id", None),
                 details={"sections": sorted(k for k, v in bundle.items() if isinstance(v, (list, dict)))})
    return Response(json.dumps(bundle, default=str, indent=2), media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="baalebos-data-export.json"',
                             "Cache-Control": "private, no-store"})


def erase_and_revoke(request: Request, db: Session, user: User, requested_by: str) -> dict:
    from backend.app.services.audit import record_event
    from backend.app.services.auth_service import revoke_access_token
    from backend.app.services.privacy import PlanCancelError, cancel_paid_plan, erase_user
    claims = (getattr(request.state, "token_claims", None) or {}) if request is not None else {}
    try:
        cancelled = cancel_paid_plan(db, user)
    except PlanCancelError as exc:
        raise HTTPException(502, str(exc))
    if cancelled:
        record_event("billing.cancelled_on_erasure", actor=None, trace_id=getattr(getattr(request, "state", None), "trace_id", None),
                     details={"plan": cancelled["plan"], "requested_by": requested_by,
                              "refund": "none issued automatically; see the refund policy"})
    result = erase_user(db, user, requested_by=requested_by)
    if requested_by == "self":
        revoke_access_token(claims.get("jti"), claims.get("exp"))
    record_event("privacy.erasure", actor=None, trace_id=getattr(getattr(request, "state", None), "trace_id", None),
                 details={"subject": result["subject"], "requested_by": requested_by, "deleted": result["deleted"],
                          "objects_deleted": result["objects_deleted"], "objects_pending": result["objects_pending"]})
    return result


@router.delete("/users/{user_id}")
def erase_user_on_request(user_id: int, request: Request, db: Session = Depends(get_db),
                          officer=Depends(require_permission("privacy:manage"))):
    """Compliance officer fulfils a verified erasure request received offline."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(404, "User not found")
    if user.role == "super_admin":
        raise HTTPException(409, "Remove the super_admin role before erasing this account.")
    result = erase_and_revoke(request, db, user, requested_by="officer")
    return {"message": "Account erased.", **{k: v for k, v in result.items() if k != "subject"}}


# ── Privacy requests (the person's side) ────────────────────────────────────

from pydantic import BaseModel, Field  # noqa: E402


class RequestIn(BaseModel):
    kind: str = Field(..., max_length=20)
    details: str | None = Field(None, max_length=4000)


class PublicRequestIn(RequestIn):
    email: str = Field(..., max_length=254)


class TokenIn(BaseModel):
    token: str = Field(..., min_length=10, max_length=200)


def _request_errors(fn):
    from backend.app.services import privacy_requests as svc
    try:
        return fn()
    except svc.WorkflowError as exc:
        raise HTTPException(409, str(exc))
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@router.get("/requests/mine")
def my_requests(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from backend.app.services import privacy_requests as svc
    return {"items": svc.mine(db, current_user), "kinds": svc.KINDS}


@router.post("/requests", status_code=201)
def make_request(body: RequestIn, request: Request, current_user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    from backend.app.services import privacy_requests as svc
    from backend.app.services.audit import record_event
    allowed, retry = hit(f"privacy-request:{current_user.id}", 5, 86400)
    if not allowed:
        raise HTTPException(429, "Too many requests today. Please try again tomorrow.", headers={"Retry-After": str(retry)})
    req = _request_errors(lambda: svc.create_from_profile(db, current_user, body.kind, body.details))
    record_event("privacy.request_received", actor=current_user, trace_id=getattr(request.state, "trace_id", None),
                 details={"ref": svc.ref(req), "kind": req.kind, "source": "profile"})
    return {"ref": svc.ref(req), "due_on": req.due_on.isoformat(),
            "message": f"Request {svc.ref(req)} received. We will answer by {req.due_on:%d %B %Y}."}


PUBLIC_REPLY = ("If the details are right, we have emailed a link to confirm the request. "
                "We start working on it once you click that link.")


@router.post("/requests/public", status_code=202)
def make_public_request(body: PublicRequestIn, request: Request, db: Session = Depends(get_db)):
    """Anyone, signed in or not. Same reply whether or not an account exists."""
    from backend.app.core.client_ip import client_ip
    from backend.app.services import privacy_requests as svc
    from backend.app.services.audit import actor_hash, record_event
    allowed_ip, retry = hit(f"privacy-public-ip:{client_ip(request)}", 5, 3600)
    allowed_email, _ = hit(f"privacy-public-email:{actor_hash((body.email or '').strip())}", 3, 86400)
    if not allowed_ip:
        raise HTTPException(429, "Too many requests. Please try again later.", headers={"Retry-After": str(retry)})
    if allowed_email:
        _request_errors(lambda: svc.create_public(db, body.email, body.kind, body.details))
        record_event("privacy.request_public", actor=None, trace_id=getattr(request.state, "trace_id", None),
                     details={"kind": body.kind})
    return {"message": PUBLIC_REPLY}


@router.post("/requests/verify")
def verify_request(body: TokenIn, request: Request, db: Session = Depends(get_db)):
    from backend.app.services import privacy_requests as svc
    from backend.app.services.audit import record_event
    req = _request_errors(lambda: svc.verify(db, body.token))
    record_event("privacy.request_verified", actor=None, trace_id=getattr(request.state, "trace_id", None),
                 details={"ref": svc.ref(req), "kind": req.kind})
    return {"ref": svc.ref(req), "kind_label": svc.KINDS[req.kind], "due_on": req.due_on.isoformat(),
            "message": f"Thank you. Request {svc.ref(req)} is confirmed. We will answer by {req.due_on:%d %B %Y}."}


@router.post("/requests/download")
def download_request(body: TokenIn, request: Request, db: Session = Depends(get_db)):
    """One-time download of the data copy for a completed access request."""
    from backend.app.services import privacy_requests as svc
    from backend.app.services.audit import record_event
    bundle = _request_errors(lambda: svc.download(db, body.token))
    record_event("privacy.request_downloaded", actor=None, trace_id=getattr(request.state, "trace_id", None),
                 details={"sections": sorted(k for k, v in bundle.items() if isinstance(v, (list, dict)))})
    return Response(json.dumps(bundle, default=str, indent=2), media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="baalebos-data-export.json"',
                             "Cache-Control": "private, no-store"})
