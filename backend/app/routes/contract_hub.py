"""Contract & hourly work hub (see services/contract_hub.py).

Console (``/api/v1/console/contract-hub``): admins only (``admin:access``).
Member page (``/api/v1/contract-work``): signed-in accounts, and only while the hub
is switched on. Admins can preview it while it is off; everyone else gets 404, so
the hub's existence isn't revealed before launch.
Click counting (``/api/v1/track/contract-click``): counts only, nothing about the visitor.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import get_current_user
from backend.app.dependencies.roles import has_permission, require_console
from backend.app.models.contract_hub import ContractPlatform
from backend.app.models.growth import bump
from backend.app.services import contract_hub as svc
from backend.app.services.audit import record_event
from backend.app.services.marketing import WorkflowError

router = APIRouter(tags=['Contract hub'])
member_router = APIRouter(tags=['Contract work'])
track_router = APIRouter(tags=['Tracking'])
admin = require_console('admin:access')


class PlatformIn(BaseModel):
    slug: str | None = Field(None, max_length=40)
    name: str | None = Field(None, max_length=80)
    label: str | None = Field(None, max_length=40)
    headline: str | None = Field(None, max_length=160)
    description: str | None = Field(None, max_length=1000)
    facts: list[str] | None = None
    pay_type: str | None = None
    url: str | None = Field(None, max_length=500)
    is_referral: bool | None = None
    disclaimer: str | None = Field(None, max_length=300)
    sort_order: int | None = None


class VerifyIn(BaseModel):
    verified: bool
    note: str | None = Field(None, max_length=500)


class StatusIn(BaseModel):
    status: str


class HubIn(BaseModel):
    enabled: bool


class ClickIn(BaseModel):
    platform: str = Field(..., max_length=40)


def _today():
    return datetime.utcnow().date()


def _platform(db: Session, platform_id: int) -> ContractPlatform:
    platform = db.get(ContractPlatform, platform_id)
    if platform is None:
        raise HTTPException(404, 'Platform not found.')
    return platform


def _audit(request: Request, user, action: str, **details):
    record_event(f'contract_hub.{action}', actor=user, details=details,
                 trace_id=getattr(request.state, 'trace_id', None))


def _run(fn, *args):
    try:
        return fn(*args)
    except WorkflowError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get('')
def overview(db: Session = Depends(get_db), _=Depends(admin)):
    return svc.overview(db, _today())


@router.put('/visibility')
def set_visibility(body: HubIn, request: Request, db: Session = Depends(get_db), user=Depends(admin)):
    enabled = _run(svc.set_enabled, db, user, body.enabled)
    _audit(request, user, 'shown_to_members' if enabled else 'hidden_from_members')
    return svc.overview(db, _today())


@router.post('/platforms', status_code=201)
def create_platform(body: PlatformIn, request: Request, db: Session = Depends(get_db), user=Depends(admin)):
    platform = _run(svc.create, db, body.model_dump(exclude_unset=True))
    _audit(request, user, 'platform_created', slug=platform.slug)
    return svc.admin_view(platform, 0)


@router.patch('/platforms/{platform_id}')
def update_platform(platform_id: int, body: PlatformIn, request: Request, db: Session = Depends(get_db),
                    user=Depends(admin)):
    platform = _platform(db, platform_id)
    fields = body.model_dump(exclude_unset=True)
    fields.pop('slug', None)                    # the short name is fixed: click counts are kept under it
    was_verified = platform.verified
    platform, _changed = _run(svc.update, db, platform, fields)
    _audit(request, user, 'platform_updated', slug=platform.slug, fields=sorted(fields),
           unverified=was_verified and not platform.verified)
    return svc.admin_view(platform, svc.clicks_30d(db, _today()).get(platform.slug, 0))


@router.put('/platforms/{platform_id}/verification')
def verify_platform(platform_id: int, body: VerifyIn, request: Request, db: Session = Depends(get_db),
                    user=Depends(admin)):
    platform = _platform(db, platform_id)
    if body.verified:
        platform = _run(svc.verify, db, platform, user, body.note)
    else:
        platform = svc.unverify(db, platform)
    _audit(request, user, 'platform_verified' if body.verified else 'platform_unverified', slug=platform.slug)
    return svc.admin_view(platform, svc.clicks_30d(db, _today()).get(platform.slug, 0))


@router.put('/platforms/{platform_id}/status')
def platform_status(platform_id: int, body: StatusIn, request: Request, db: Session = Depends(get_db),
                    user=Depends(admin)):
    platform = _run(svc.set_status, db, _platform(db, platform_id), body.status)
    _audit(request, user, 'platform_status', slug=platform.slug, status=platform.status)
    return svc.admin_view(platform, svc.clicks_30d(db, _today()).get(platform.slug, 0))


@router.delete('/platforms/{platform_id}', status_code=204)
def delete_platform(platform_id: int, request: Request, db: Session = Depends(get_db), user=Depends(admin)):
    platform = _platform(db, platform_id)
    if platform.status == 'live':
        raise HTTPException(409, 'Move the platform back to draft before deleting it.')
    slug = platform.slug
    db.delete(platform)
    db.commit()
    _audit(request, user, 'platform_deleted', slug=slug)
    return Response(status_code=204)


@member_router.get('')
def contract_work(db: Session = Depends(get_db), user=Depends(get_current_user)):
    enabled = svc.hub_enabled(db)
    preview = not enabled and has_permission(db, user, 'admin:access')
    if not enabled and not preview:
        raise HTTPException(404, 'Not found.')
    return {'enabled': enabled, 'preview': preview, 'platforms': [svc.public(p) for p in svc.visible(db)]}


@track_router.post('/contract-click', status_code=204)
def count_click(body: ClickIn, request: Request, db: Session = Depends(get_db)):
    """Count one click on a hub platform. Counts only: nothing about the visitor is stored."""
    if not svc.hub_enabled(db) or body.platform not in {p.slug for p in svc.visible(db)}:
        raise HTTPException(404, 'Unknown platform.')
    from backend.app.core.client_ip import client_ip
    from backend.app.core.rate_limit import hit
    allowed, _ = hit(f'contract-click:{client_ip(request)}:{body.platform}', 10, 3600)
    if allowed:
        bump(db, svc.CLICK_PREFIX + body.platform)
    return Response(status_code=204)
