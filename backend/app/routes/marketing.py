"""Team console: Marketing > Campaigns (see services/marketing.py), and the
public tracked link /api/v1/go/<code>.

Reading needs ``marketing:read``; creating and editing need ``marketing:manage``;
approving campaigns and feature wording needs ``marketing:approve``. Every
change is written to the audit log (ids, codes and field names only).
"""
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.database import get_db
from backend.app.dependencies.roles import has_permission, require_console
from backend.app.models import growth as growth_model
from backend.app.models.marketing import MarketingCampaign, MarketingFeature, MarketingPost
from backend.app.services import marketing as svc
from backend.app.services.audit import record_event

router = APIRouter(tags=['Marketing'])
go_router = APIRouter(tags=['Marketing links'])
read = require_console('marketing:read')
manage = require_console('marketing:manage')
approve = require_console('marketing:approve')


class CampaignIn(BaseModel):
    name: str = Field(..., max_length=200)
    goal: str | None = Field(None, max_length=1000)
    channels: list[str] = Field(default_factory=list, max_length=10)
    starts_on: date | None = None
    ends_on: date | None = None
    owner_id: int | None = None
    code: str | None = Field(None, max_length=40)


class CampaignPatch(BaseModel):
    name: str | None = Field(None, max_length=200)
    goal: str | None = Field(None, max_length=1000)
    channels: list[str] | None = Field(None, max_length=10)
    starts_on: date | None = None
    ends_on: date | None = None
    owner_id: int | None = None


class NoteIn(BaseModel):
    note: str = Field(..., max_length=1000)


class PostIn(BaseModel):
    day: date
    channel: str = Field(..., max_length=20)
    text: str = Field(..., max_length=2000)
    campaign_id: int | None = None


class PostPatch(BaseModel):
    day: date | None = None
    channel: str | None = Field(None, max_length=20)
    text: str | None = Field(None, max_length=2000)
    status: str | None = Field(None, max_length=10)
    post_url: str | None = Field(None, max_length=500)


class FeatureIn(BaseModel):
    name: str = Field(..., max_length=120)
    wording: str = Field(..., max_length=2000)


class FeaturePatch(BaseModel):
    name: str | None = Field(None, max_length=120)
    wording: str | None = Field(None, max_length=2000)


class PromotedIn(BaseModel):
    day: date


def _run(fn):
    try:
        return fn()
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    except svc.WorkflowError as exc:
        raise HTTPException(409, str(exc))
    except ValueError as exc:
        raise HTTPException(422, str(exc))


def _get(db: Session, model, item_id: int, what: str):
    item = db.get(model, item_id)
    if not item:
        raise HTTPException(404, f'{what} not found.')
    return item


def _audit(request: Request, user, action: str, **details):
    record_event(f'marketing.{action}', actor=user, trace_id=getattr(request.state, 'trace_id', None), details=details)


def _api_base(request: Request) -> str:
    return settings.API_PUBLIC_URL or str(request.base_url)


def _today() -> date:
    return datetime.utcnow().date()


def _payload(db: Session, request: Request, user) -> dict:
    data = svc.overview(db, _api_base(request), _today())
    if has_permission(db, user, 'partners:read'):
        # Joint campaigns (M4): name the partners on each campaign for people who can see partnerships.
        from backend.app.services.partnerships import partners_by_campaign
        joint = partners_by_campaign(db)
        for campaign in data.get('campaigns', []):
            campaign['partners'] = joint.get(campaign['id'], [])
    return {**data,
            'can_manage': has_permission(db, user, 'marketing:manage'),
            'can_approve': has_permission(db, user, 'marketing:approve')}


def _campaign(db: Session, request: Request, campaign: MarketingCampaign) -> dict:
    counts = svc.results(db, [campaign.code])
    return svc.campaign_view(db, campaign, _today(), counts, _api_base(request))


# ── Overview and campaigns ───────────────────────────────────────────────────

@router.get('')
def overview(request: Request, db: Session = Depends(get_db), user=Depends(read)):
    return _payload(db, request, user)


@router.post('/campaigns', status_code=201)
def create_campaign(body: CampaignIn, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    campaign = _run(lambda: svc.create_campaign(db, user, body.name, body.goal, body.channels, body.starts_on,
                                                body.ends_on, body.owner_id, body.code))
    _audit(request, user, 'campaign_created', campaign_id=campaign.id, code=campaign.code)
    return _campaign(db, request, campaign)


@router.patch('/campaigns/{campaign_id}')
def edit_campaign(campaign_id: int, body: CampaignPatch, request: Request, db: Session = Depends(get_db),
                  user=Depends(manage)):
    campaign = _get(db, MarketingCampaign, campaign_id, 'Campaign')
    changed = _run(lambda: svc.update_campaign(db, campaign, **body.model_dump(exclude_unset=True)))
    if changed:
        _audit(request, user, 'campaign_updated', campaign_id=campaign.id, code=campaign.code, fields=changed)
    return _campaign(db, request, campaign)


@router.post('/campaigns/{campaign_id}/approve')
def approve_campaign(campaign_id: int, request: Request, db: Session = Depends(get_db), user=Depends(approve)):
    campaign = _get(db, MarketingCampaign, campaign_id, 'Campaign')
    _run(lambda: svc.approve_campaign(db, user, campaign))
    _audit(request, user, 'campaign_approved', campaign_id=campaign.id, code=campaign.code)
    return _campaign(db, request, campaign)


@router.post('/campaigns/{campaign_id}/send-back')
def send_back(campaign_id: int, body: NoteIn, request: Request, db: Session = Depends(get_db),
              user=Depends(approve)):
    campaign = _get(db, MarketingCampaign, campaign_id, 'Campaign')
    _run(lambda: svc.send_back(db, campaign, body.note))
    _audit(request, user, 'campaign_sent_back', campaign_id=campaign.id, code=campaign.code)
    return _campaign(db, request, campaign)


@router.post('/campaigns/{campaign_id}/cancel')
def cancel_campaign(campaign_id: int, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    campaign = _get(db, MarketingCampaign, campaign_id, 'Campaign')
    if campaign.status == 'approved' and not has_permission(db, user, 'marketing:approve'):
        raise HTTPException(403, 'Only an approver can cancel an approved campaign.')
    _run(lambda: svc.cancel_campaign(db, campaign))
    _audit(request, user, 'campaign_cancelled', campaign_id=campaign.id, code=campaign.code)
    return _campaign(db, request, campaign)


# ── Content calendar ─────────────────────────────────────────────────────────

@router.get('/calendar')
def calendar(week: date | None = None, db: Session = Depends(get_db), user=Depends(read)):
    return svc.calendar(db, week or _today())


@router.post('/posts', status_code=201)
def create_post(body: PostIn, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    post = _run(lambda: svc.create_post(db, user, body.day, body.channel, body.text, body.campaign_id))
    _audit(request, user, 'post_planned', post_id=post.id, channel=post.channel, day=post.day.isoformat())
    return svc.post_view(post, dict(db.query(MarketingCampaign.id, MarketingCampaign.name)))


@router.patch('/posts/{post_id}')
def edit_post(post_id: int, body: PostPatch, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    post = _get(db, MarketingPost, post_id, 'Post')
    changed = _run(lambda: svc.update_post(db, post, **body.model_dump(exclude_unset=True)))
    if changed:
        _audit(request, user, 'post_updated', post_id=post.id, fields=changed, status=post.status)
    return svc.post_view(post, dict(db.query(MarketingCampaign.id, MarketingCampaign.name)))


@router.delete('/posts/{post_id}', status_code=204)
def delete_post(post_id: int, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    post = _get(db, MarketingPost, post_id, 'Post')
    _run(lambda: svc.delete_post(db, post))
    _audit(request, user, 'post_deleted', post_id=post_id)


# ── Feature promotion ────────────────────────────────────────────────────────

@router.post('/features', status_code=201)
def create_feature(body: FeatureIn, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    feature = _run(lambda: svc.create_feature(db, user, body.name, body.wording))
    _audit(request, user, 'feature_added', feature_id=feature.id)
    return svc.feature_view(db, feature)


@router.patch('/features/{feature_id}')
def edit_feature(feature_id: int, body: FeaturePatch, request: Request, db: Session = Depends(get_db),
                 user=Depends(manage)):
    feature = _get(db, MarketingFeature, feature_id, 'Feature')
    changed = _run(lambda: svc.update_feature(db, feature, body.name, body.wording))
    if changed:
        _audit(request, user, 'feature_updated', feature_id=feature.id, fields=changed)
    return svc.feature_view(db, feature)


@router.post('/features/{feature_id}/approve')
def approve_feature(feature_id: int, request: Request, db: Session = Depends(get_db), user=Depends(approve)):
    feature = _get(db, MarketingFeature, feature_id, 'Feature')
    _run(lambda: svc.approve_feature(db, user, feature))
    _audit(request, user, 'feature_approved', feature_id=feature.id)
    return svc.feature_view(db, feature)


@router.post('/features/{feature_id}/promoted')
def mark_promoted(feature_id: int, body: PromotedIn, request: Request, db: Session = Depends(get_db),
                  user=Depends(manage)):
    feature = _get(db, MarketingFeature, feature_id, 'Feature')
    _run(lambda: svc.mark_promoted(db, feature, body.day, _today()))
    _audit(request, user, 'feature_promoted', feature_id=feature.id, day=body.day.isoformat())
    return svc.feature_view(db, feature)


# ── Public tracked link ──────────────────────────────────────────────────────

@go_router.get('/{code}', include_in_schema=False)
def follow(code: str, request: Request, ch: str | None = None, to: str | None = None, db: Session = Depends(get_db)):
    """Count one click on a tracked link and send the visitor on. Nothing about the visitor is stored.

    * campaign (approved and live): the site with the campaign's UTM tags;
    * community (active): ``?to=join`` goes to the community's own invite link and counts a join
      click; otherwise the site with utm_medium=community;
    * community activity (not cancelled): the site with utm_medium=community_event;
    * partner (active): the site with utm_medium=partner.
    Unknown or inactive codes go to the home page uncounted."""
    from backend.app.services import community as community_svc
    code = (code or '').lower()[:40]
    home = settings.FRONTEND_URL.rstrip('/') + '/'
    target = community_svc.go_target(db, code, _today())
    if target is None:
        return RedirectResponse(home, status_code=302)
    kind, item = target
    human = not svc.is_bot(request.headers.get('user-agent'))
    if kind == 'community' and to == 'join':
        if not item.join_url:
            return RedirectResponse(home, status_code=302)
        if human:
            growth_model.bump(db, community_svc.JOIN_PREFIX + item.code)
        return RedirectResponse(item.join_url, status_code=302)
    if human:
        growth_model.bump(db, svc.CLICK_PREFIX + item.code)
    if kind == 'campaign':
        return RedirectResponse(svc.landing_url(settings.FRONTEND_URL, item.code, (ch or '').lower()), status_code=302)
    if kind == 'community':
        return RedirectResponse(svc.landing_url(settings.FRONTEND_URL, item.code, item.platform, 'community'),
                                status_code=302)
    if kind == 'partner':
        return RedirectResponse(svc.landing_url(settings.FRONTEND_URL, item.code, None, 'partner'), status_code=302)
    return RedirectResponse(svc.landing_url(settings.FRONTEND_URL, item.code, None, 'community_event'), status_code=302)
