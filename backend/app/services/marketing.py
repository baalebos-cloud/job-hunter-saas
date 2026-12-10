"""Marketing M1: campaigns, the content calendar and the feature promotion list.

Campaign status is stored as draft, approved or cancelled. What staff see
(draft, scheduled, live, ended, cancelled) follows from the approved dates, so
nobody has to remember to switch a campaign on or off.

Results are counted, never typed in:
* clicks: the campaign's tracked link /api/v1/go/<code> (growth_counters
  ``campaign_click:<code>``, one row per day, no IP address or user id);
* sign-ups, verified and paid: job-seeker accounts whose stored
  signup_utm_campaign equals the campaign code.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.models.growth import GrowthCounter
from backend.app.models.marketing import MarketingCampaign, MarketingFeature, MarketingPost
from backend.app.models.subscription import Subscription
from backend.app.models.user import User

CHANNELS = {
    'linkedin': 'LinkedIn', 'x': 'X', 'instagram': 'Instagram', 'facebook': 'Facebook', 'tiktok': 'TikTok',
    'youtube': 'YouTube', 'whatsapp': 'WhatsApp', 'telegram': 'Telegram', 'email': 'Email', 'other': 'Other',
}
POST_STATUSES = ('planned', 'posted', 'skipped')
PAID = ('pro', 'enterprise')
CLICK_PREFIX = 'campaign_click:'
_CODE = re.compile(r'^[a-z0-9][a-z0-9_-]{2,39}$')
# Link-preview fetchers and scripts, so a shared link is not counted as a click.
_BOTS = re.compile(r'bot|crawl|spider|preview|facebookexternalhit|slurp|^whatsapp/|curl|wget|python-requests', re.I)


class WorkflowError(Exception):
    """The action is not allowed in the item's current state (HTTP 409)."""


# ── Helpers ──────────────────────────────────────────────────────────────────

def _channels(raw) -> list[str]:
    items = raw if isinstance(raw, (list, tuple)) else (raw or '').split(',')
    out = []
    for item in items:
        key = (item or '').strip().lower()
        if not key:
            continue
        if key not in CHANNELS:
            raise ValueError(f'Unknown channel "{key}".')
        if key not in out:
            out.append(key)
    return out


def slug(text: str) -> str:
    slug = re.sub(r'[^a-z0-9]+', '-', (text or '').lower()).strip('-')[:32].strip('-')
    return slug if len(slug) >= 3 else f'campaign-{slug}'.strip('-')


def code_taken(db: Session, code: str) -> bool:
    """Tracked-link codes are shared by campaigns, communities, community activities and partners,
    so that a sign-up's utm_campaign belongs to exactly one of them."""
    from backend.app.models.community import Community, CommunityActivity
    from backend.app.models.partner import Partner
    return any(db.query(model.id).filter(model.code == code).first()
               for model in (MarketingCampaign, Community, CommunityActivity, Partner))


def unique_code(db: Session, wanted: str) -> str:
    code, n = wanted, 2
    while code_taken(db, code):
        code = f'{wanted[:36]}-{n}'
        n += 1
    return code


def _check_dates(starts_on, ends_on):
    if starts_on and ends_on and ends_on < starts_on:
        raise ValueError('The end date is before the start date.')


def display_status(c: MarketingCampaign, today: date) -> str:
    if c.status != 'approved':
        return c.status
    if c.starts_on and today < c.starts_on:
        return 'scheduled'
    if c.ends_on and today > c.ends_on:
        return 'ended'
    return 'live'


def is_bot(user_agent: str | None) -> bool:
    return not user_agent or bool(_BOTS.search(user_agent))


# ── Campaigns ────────────────────────────────────────────────────────────────

def create_campaign(db: Session, user, name: str, goal=None, channels=(), starts_on=None, ends_on=None,
                    owner_id=None, code: str | None = None) -> MarketingCampaign:
    name = (name or '').strip()
    if not name:
        raise ValueError('Give the campaign a name.')
    _check_dates(starts_on, ends_on)
    if code:
        code = code.strip().lower()
        if not _CODE.match(code):
            raise ValueError('The tracking code needs 3 to 40 lower-case letters, digits, "-" or "_".')
        if code_taken(db, code):
            raise WorkflowError('Another campaign, community or partner already uses this tracking code.')
    else:
        code = unique_code(db, slug(name))
    campaign = MarketingCampaign(code=code, name=name[:200], goal=(goal or '').strip()[:1000] or None,
                                 channels=','.join(_channels(channels)), starts_on=starts_on, ends_on=ends_on,
                                 owner_id=owner_id or user.id, status='draft', created_by=user.id)
    db.add(campaign)
    db.commit()
    return campaign


def update_campaign(db: Session, campaign: MarketingCampaign, **fields) -> list[str]:
    if campaign.status != 'draft':
        raise WorkflowError('Only drafts can be edited. Send the campaign back to draft first.')
    changed = []
    if 'name' in fields and fields['name'] is not None:
        name = fields['name'].strip()
        if not name:
            raise ValueError('Give the campaign a name.')
        if name != campaign.name:
            campaign.name, changed = name[:200], changed + ['name']
    if 'goal' in fields and fields['goal'] is not None:
        goal = fields['goal'].strip()[:1000] or None
        if goal != campaign.goal:
            campaign.goal, changed = goal, changed + ['goal']
    if 'channels' in fields and fields['channels'] is not None:
        channels = ','.join(_channels(fields['channels']))
        if channels != campaign.channels:
            campaign.channels, changed = channels, changed + ['channels']
    starts_on = fields['starts_on'] if 'starts_on' in fields else campaign.starts_on
    ends_on = fields['ends_on'] if 'ends_on' in fields else campaign.ends_on
    _check_dates(starts_on, ends_on)
    if starts_on != campaign.starts_on:
        campaign.starts_on, changed = starts_on, changed + ['starts_on']
    if ends_on != campaign.ends_on:
        campaign.ends_on, changed = ends_on, changed + ['ends_on']
    if 'owner_id' in fields and fields['owner_id'] and fields['owner_id'] != campaign.owner_id:
        campaign.owner_id, changed = fields['owner_id'], changed + ['owner']
    if changed:
        db.commit()
    return changed


def approve_campaign(db: Session, user, campaign: MarketingCampaign) -> None:
    if campaign.status != 'draft':
        raise WorkflowError('Only drafts can be approved.')
    if not campaign.channels:
        raise WorkflowError('Choose at least one channel before approval.')
    if not (campaign.starts_on and campaign.ends_on):
        raise WorkflowError('Set a start and end date before approval.')
    campaign.status, campaign.approved_by, campaign.approved_at = 'approved', user.id, datetime.utcnow()
    campaign.review_note = None
    db.commit()


def send_back(db: Session, campaign: MarketingCampaign, note: str) -> None:
    if campaign.status != 'approved':
        raise WorkflowError('Only approved campaigns can be sent back to draft.')
    note = (note or '').strip()
    if not note:
        raise ValueError('Say what needs to change.')
    campaign.status, campaign.review_note = 'draft', note[:1000]
    campaign.approved_by = campaign.approved_at = None
    db.commit()


def cancel_campaign(db: Session, campaign: MarketingCampaign) -> None:
    if campaign.status == 'cancelled':
        raise WorkflowError('This campaign is already cancelled.')
    campaign.status = 'cancelled'
    db.commit()


def tracked_link(api_base: str, code: str, channel: str) -> str:
    return f"{api_base.rstrip('/')}/api/v1/go/{code}?ch={channel}"


def landing_url(frontend: str, code: str, channel: str | None, medium: str = 'campaign') -> str:
    source = channel if channel in CHANNELS else medium
    return f"{frontend.rstrip('/')}/?utm_source={source}&utm_medium={medium}&utm_campaign={code}"


def results(db: Session, codes: list[str]) -> dict:
    """Clicks, sign-ups, verified and paid accounts per campaign code."""
    out = {code: {'clicks': 0, 'signups': 0, 'verified': 0, 'paid': 0} for code in codes}
    if not codes:
        return out
    kinds = {CLICK_PREFIX + code: code for code in codes}
    for kind, total in (db.query(GrowthCounter.kind, func.sum(GrowthCounter.count))
                        .filter(GrowthCounter.kind.in_(list(kinds))).group_by(GrowthCounter.kind)):
        out[kinds[kind]]['clicks'] = int(total or 0)
    paid_ids = {uid for (uid,) in db.query(Subscription.user_id).filter(
        Subscription.plan.in_(PAID), Subscription.status == 'active')}
    rows = (db.query(User.id, User.is_verified, func.lower(User.signup_utm_campaign))
            .filter(User.is_hr.isnot(True), User.role.is_(None),
                    func.lower(User.signup_utm_campaign).in_(codes)).all())
    for uid, verified, code in rows:
        bucket = out[code]
        bucket['signups'] += 1
        bucket['verified'] += 1 if verified else 0
        bucket['paid'] += 1 if uid in paid_ids else 0
    return out


def _name(db: Session, user_id):
    if not user_id:
        return None
    user = db.get(User, user_id)
    return (user.full_name or 'Staff member') if user else None


def campaign_view(db: Session, c: MarketingCampaign, today: date, counts: dict, api_base: str) -> dict:
    channels = [k for k in (c.channels or '').split(',') if k]
    return {
        'id': c.id, 'code': c.code, 'name': c.name, 'goal': c.goal, 'channels': channels,
        'starts_on': c.starts_on.isoformat() if c.starts_on else None,
        'ends_on': c.ends_on.isoformat() if c.ends_on else None,
        'status': c.status, 'display_status': display_status(c, today), 'review_note': c.review_note,
        'owner_id': c.owner_id, 'owner': _name(db, c.owner_id),
        'approved_by': _name(db, c.approved_by), 'approved_at': c.approved_at.isoformat() if c.approved_at else None,
        'links': [{'channel': ch, 'url': tracked_link(api_base, c.code, ch)} for ch in channels]
        if c.status == 'approved' else [],
        'results': counts.get(c.code, {'clicks': 0, 'signups': 0, 'verified': 0, 'paid': 0}),
        'updated_at': c.updated_at.isoformat() if c.updated_at else None,
    }


# ── Content calendar ─────────────────────────────────────────────────────────

def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def create_post(db: Session, user, day: date, channel: str, text: str, campaign_id=None) -> MarketingPost:
    channel = (channel or '').strip().lower()
    if channel not in CHANNELS:
        raise ValueError(f'Unknown channel "{channel}".')
    text = (text or '').strip()
    if not text:
        raise ValueError('Write what will be posted.')
    if campaign_id and not db.get(MarketingCampaign, campaign_id):
        raise LookupError('Campaign not found.')
    post = MarketingPost(day=day, channel=channel, text=text[:2000], campaign_id=campaign_id or None,
                         status='planned', created_by=user.id)
    db.add(post)
    db.commit()
    return post


def update_post(db: Session, post: MarketingPost, **fields) -> list[str]:
    changed = []
    final = post.status != 'planned'   # posted and skipped posts are a permanent record
    if final and any(fields.get(k) is not None for k in ('day', 'channel', 'text')):
        raise WorkflowError('Only planned posts can be moved or rewritten.')
    if fields.get('status') is not None:
        status = fields['status']
        if status not in POST_STATUSES:
            raise ValueError('Status must be planned, posted or skipped.')
        if final and status != post.status:
            raise WorkflowError('A posted or skipped post cannot change status again.')
        if status != post.status:
            post.status, changed = status, changed + ['status']
    if fields.get('post_url') is not None:
        url = fields['post_url'].strip()
        if url and not re.match(r'^https://', url):
            raise ValueError('The post link must start with https://')
        if (url or None) != post.post_url:
            post.post_url, changed = url or None, changed + ['post_url']
    if fields.get('day') is not None and fields['day'] != post.day:
        post.day, changed = fields['day'], changed + ['day']
    if fields.get('channel') is not None:
        channel = fields['channel'].strip().lower()
        if channel not in CHANNELS:
            raise ValueError(f'Unknown channel "{channel}".')
        if channel != post.channel:
            post.channel, changed = channel, changed + ['channel']
    if fields.get('text') is not None:
        text = fields['text'].strip()
        if not text:
            raise ValueError('Write what will be posted.')
        if text != post.text:
            post.text, changed = text[:2000], changed + ['text']
    if changed:
        db.commit()
    return changed


def delete_post(db: Session, post: MarketingPost) -> None:
    if post.status != 'planned':
        raise WorkflowError('Posted and skipped posts stay on the calendar as a record.')
    db.delete(post)
    db.commit()


def post_view(p: MarketingPost, campaigns: dict) -> dict:
    return {'id': p.id, 'day': p.day.isoformat(), 'channel': p.channel, 'text': p.text, 'status': p.status,
            'post_url': p.post_url, 'campaign_id': p.campaign_id, 'campaign': campaigns.get(p.campaign_id)}


def calendar(db: Session, start: date) -> dict:
    start = week_start(start)
    end = start + timedelta(days=6)
    posts = (db.query(MarketingPost).filter(MarketingPost.day >= start, MarketingPost.day <= end)
             .order_by(MarketingPost.day, MarketingPost.id).all())
    names = dict(db.query(MarketingCampaign.id, MarketingCampaign.name))
    return {'week_start': start.isoformat(), 'week_end': end.isoformat(),
            'posts': [post_view(p, names) for p in posts],
            'totals': {s: sum(1 for p in posts if p.status == s) for s in POST_STATUSES}}


# ── Feature promotion ────────────────────────────────────────────────────────

def create_feature(db: Session, user, name: str, wording: str) -> MarketingFeature:
    name, wording = (name or '').strip(), (wording or '').strip()
    if not name or not wording:
        raise ValueError('Give the feature a name and the wording to use.')
    feature = MarketingFeature(name=name[:120], wording=wording[:2000], status='draft', created_by=user.id)
    db.add(feature)
    db.commit()
    return feature


def update_feature(db: Session, feature: MarketingFeature, name=None, wording=None) -> list[str]:
    changed = []
    if name is not None and name.strip() and name.strip() != feature.name:
        feature.name, changed = name.strip()[:120], changed + ['name']
    if wording is not None:
        wording = wording.strip()
        if not wording:
            raise ValueError('The wording cannot be empty.')
        if wording != feature.wording:
            feature.wording, changed = wording[:2000], changed + ['wording']
            # New wording needs a new approval.
            feature.status, feature.approved_by, feature.approved_at = 'draft', None, None
    if changed:
        db.commit()
    return changed


def approve_feature(db: Session, user, feature: MarketingFeature) -> None:
    if feature.status == 'approved':
        raise WorkflowError('This wording is already approved.')
    feature.status, feature.approved_by, feature.approved_at = 'approved', user.id, datetime.utcnow()
    db.commit()


def mark_promoted(db: Session, feature: MarketingFeature, day: date, today: date) -> None:
    if feature.status != 'approved':
        raise WorkflowError('Only approved wording can be promoted.')
    if day > today:
        raise ValueError('The promotion date cannot be in the future.')
    feature.last_promoted_on = day
    db.commit()


def feature_view(db: Session, f: MarketingFeature) -> dict:
    return {'id': f.id, 'name': f.name, 'wording': f.wording, 'status': f.status,
            'approved_by': _name(db, f.approved_by), 'approved_at': f.approved_at.isoformat() if f.approved_at else None,
            'last_promoted_on': f.last_promoted_on.isoformat() if f.last_promoted_on else None}


# ── Overview ─────────────────────────────────────────────────────────────────

def overview(db: Session, api_base: str, today: date | None = None) -> dict:
    today = today or datetime.utcnow().date()
    campaigns = db.query(MarketingCampaign).order_by(MarketingCampaign.created_at.desc(), MarketingCampaign.id.desc()).all()
    counts = results(db, [c.code for c in campaigns])
    views = [campaign_view(db, c, today, counts, api_base) for c in campaigns]
    statuses = ('draft', 'scheduled', 'live', 'ended', 'cancelled')
    features = db.query(MarketingFeature).order_by(MarketingFeature.name).all()
    return {
        'today': today.isoformat(),
        'channels': [{'key': k, 'label': v} for k, v in CHANNELS.items()],
        'campaigns': views,
        'by_status': {s: sum(1 for v in views if v['display_status'] == s) for s in statuses},
        'features': [feature_view(db, f) for f in features],
    }
