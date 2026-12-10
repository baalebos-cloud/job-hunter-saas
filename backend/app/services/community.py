"""Marketing M2: community development.

* Communities have two tracked links. The join link counts clicks
  (``community_join:<code>``) and sends people to the community's own invite
  link; the site link counts clicks and sign-ups to Baalebos from posts in the
  community. Member counts are read off the platform by staff and labelled so.
* Activities (webinars, AMAs, challenges, meetups) have a site link; attendance
  is entered by staff after the event.
* Guidelines are versioned: one draft at a time, approved by marketing:approve,
  older versions kept as superseded.
* The relationship log holds names of moderators and key members (personal
  data) and is only shown to community:contacts.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from backend.app.models.community import (Community, CommunityActivity, CommunityContact, CommunityGuideline,
                                          CommunityMemberCount)
from backend.app.models.growth import GrowthCounter
from backend.app.models.user import User
from backend.app.services import marketing as mk
from backend.app.services.marketing import WorkflowError

PLATFORMS = {'whatsapp': 'WhatsApp', 'discord': 'Discord', 'telegram': 'Telegram', 'linkedin': 'LinkedIn group',
             'facebook': 'Facebook group', 'slack': 'Slack', 'other': 'Other'}
ACTIVITY_KINDS = {'webinar': 'Webinar', 'ama': 'AMA', 'challenge': 'Challenge', 'meetup': 'Meetup', 'other': 'Other'}
RELATIONS = {'moderator': 'Moderator', 'key_member': 'Key member', 'creator': 'Creator', 'other': 'Other'}
JOIN_PREFIX = 'community_join:'


def _https(url: str | None) -> str | None:
    url = (url or '').strip()
    if not url:
        return None
    if not re.match(r'^https://[^\s/]+\.[^\s]+$', url):
        raise ValueError('The invite link must be a full https:// address.')
    return url[:500]


def _name(db: Session, user_id):
    user = db.get(User, user_id) if user_id else None
    return (user.full_name or 'Staff member') if user else None


# ── Communities ──────────────────────────────────────────────────────────────

def create_community(db: Session, user, name: str, platform: str, join_url=None, description=None,
                     owner_id=None) -> Community:
    name = (name or '').strip()
    if not name:
        raise ValueError('Give the community a name.')
    if platform not in PLATFORMS:
        raise ValueError('Choose a platform.')
    community = Community(code=mk.unique_code(db, mk.slug(name)), name=name[:160], platform=platform,
                          join_url=_https(join_url), description=(description or '').strip()[:1000] or None,
                          owner_id=owner_id or user.id, status='active', created_by=user.id)
    db.add(community)
    db.commit()
    return community


def update_community(db: Session, community: Community, **fields) -> list[str]:
    changed = []
    if fields.get('name') is not None:
        name = fields['name'].strip()
        if not name:
            raise ValueError('Give the community a name.')
        if name != community.name:
            community.name, changed = name[:160], changed + ['name']
    if fields.get('platform') is not None:
        if fields['platform'] not in PLATFORMS:
            raise ValueError('Choose a platform.')
        if fields['platform'] != community.platform:
            community.platform, changed = fields['platform'], changed + ['platform']
    if 'join_url' in fields:
        url = _https(fields['join_url'])
        if url != community.join_url:
            community.join_url, changed = url, changed + ['join_url']
    if 'description' in fields:
        text = (fields['description'] or '').strip()[:1000] or None
        if text != community.description:
            community.description, changed = text, changed + ['description']
    if fields.get('owner_id') and fields['owner_id'] != community.owner_id:
        community.owner_id, changed = fields['owner_id'], changed + ['owner']
    if fields.get('status') is not None:
        if fields['status'] not in ('active', 'archived'):
            raise ValueError('Status must be active or archived.')
        if fields['status'] != community.status:
            community.status, changed = fields['status'], changed + ['status']
    if changed:
        db.commit()
    return changed


def record_members(db: Session, user, community: Community, members: int, as_of: date, today: date) -> None:
    if members < 0 or members > 10_000_000:
        raise ValueError('Enter the member count shown on the platform.')
    if as_of > today:
        raise ValueError('The date cannot be in the future.')
    db.add(CommunityMemberCount(community_id=community.id, members=members, as_of=as_of, entered_by=user.id))
    db.commit()


def _join_clicks(db: Session, codes: list[str]) -> dict:
    kinds = {JOIN_PREFIX + c: c for c in codes}
    if not kinds:
        return {}
    return {kinds[k]: int(t or 0) for k, t in db.query(GrowthCounter.kind, func.sum(GrowthCounter.count))
            .filter(GrowthCounter.kind.in_(list(kinds))).group_by(GrowthCounter.kind)}


def community_view(db: Session, c: Community, counts: dict, joins: dict, history: list, api_base: str) -> dict:
    latest = history[0] if history else None
    previous = history[1] if len(history) > 1 else None
    base = api_base.rstrip('/')
    return {
        'id': c.id, 'code': c.code, 'name': c.name, 'platform': c.platform, 'join_url': c.join_url,
        'description': c.description, 'status': c.status, 'owner_id': c.owner_id, 'owner': _name(db, c.owner_id),
        'members': {'count': latest.members, 'as_of': latest.as_of.isoformat(),
                    'entered_by': _name(db, latest.entered_by),
                    'change': latest.members - previous.members if previous else None} if latest else None,
        'members_history': [{'count': h.members, 'as_of': h.as_of.isoformat()} for h in history[:12]],
        'links': {'join': f'{base}/api/v1/go/{c.code}?to=join' if c.join_url else None,
                  'site': f'{base}/api/v1/go/{c.code}'},
        'join_clicks': joins.get(c.code, 0),
        'results': counts.get(c.code, {'clicks': 0, 'signups': 0, 'verified': 0, 'paid': 0}),
    }


# ── Activities ───────────────────────────────────────────────────────────────

def create_activity(db: Session, user, kind: str, title: str, starts_on: date, ends_on=None, host=None,
                    community_id=None) -> CommunityActivity:
    if kind not in ACTIVITY_KINDS:
        raise ValueError('Choose the kind of activity.')
    title = (title or '').strip()
    if not title:
        raise ValueError('Give the activity a title.')
    if ends_on and ends_on < starts_on:
        raise ValueError('The end date is before the start date.')
    if community_id and not db.get(Community, community_id):
        raise LookupError('Community not found.')
    activity = CommunityActivity(code=mk.unique_code(db, mk.slug(title)), kind=kind, title=title[:200],
                                 host=(host or '').strip()[:120] or None, starts_on=starts_on, ends_on=ends_on,
                                 community_id=community_id or None, status='planned', created_by=user.id)
    db.add(activity)
    db.commit()
    return activity


def update_activity(db: Session, activity: CommunityActivity, **fields) -> list[str]:
    if activity.status != 'planned':
        raise WorkflowError('Only planned activities can be changed.')
    changed = []
    for key, limit in (('title', 200), ('host', 120)):
        if fields.get(key) is not None:
            value = fields[key].strip()[:limit] or None
            if key == 'title' and not value:
                raise ValueError('Give the activity a title.')
            if value != getattr(activity, key):
                setattr(activity, key, value)
                changed.append(key)
    if fields.get('kind') is not None:
        if fields['kind'] not in ACTIVITY_KINDS:
            raise ValueError('Choose the kind of activity.')
        if fields['kind'] != activity.kind:
            activity.kind, changed = fields['kind'], changed + ['kind']
    starts_on = fields.get('starts_on') or activity.starts_on
    ends_on = fields['ends_on'] if 'ends_on' in fields else activity.ends_on
    if ends_on and ends_on < starts_on:
        raise ValueError('The end date is before the start date.')
    if starts_on != activity.starts_on:
        activity.starts_on, changed = starts_on, changed + ['starts_on']
    if ends_on != activity.ends_on:
        activity.ends_on, changed = ends_on, changed + ['ends_on']
    if changed:
        db.commit()
    return changed


def complete_activity(db: Session, activity: CommunityActivity, attendance: int | None, today: date) -> None:
    if activity.status != 'planned':
        raise WorkflowError('This activity is already closed.')
    if activity.starts_on > today:
        raise WorkflowError('An activity can only be marked done once it has started.')
    if attendance is not None and attendance < 0:
        raise ValueError('Attendance cannot be negative.')
    activity.status, activity.attendance = 'done', attendance
    db.commit()


def cancel_activity(db: Session, activity: CommunityActivity) -> None:
    if activity.status != 'planned':
        raise WorkflowError('This activity is already closed.')
    activity.status = 'cancelled'
    db.commit()


def activity_view(a: CommunityActivity, counts: dict, names: dict, api_base: str) -> dict:
    return {'id': a.id, 'code': a.code, 'kind': a.kind, 'title': a.title, 'host': a.host,
            'community_id': a.community_id, 'community': names.get(a.community_id),
            'starts_on': a.starts_on.isoformat(), 'ends_on': a.ends_on.isoformat() if a.ends_on else None,
            'status': a.status, 'attendance': a.attendance,
            'link': f"{api_base.rstrip('/')}/api/v1/go/{a.code}" if a.status != 'cancelled' else None,
            'results': counts.get(a.code, {'clicks': 0, 'signups': 0, 'verified': 0, 'paid': 0})}


# ── Guidelines ───────────────────────────────────────────────────────────────

def save_draft(db: Session, user, body: str, change_note: str | None) -> CommunityGuideline:
    body = (body or '').strip()
    if len(body) < 20:
        raise ValueError('Write the guidelines (at least a few sentences).')
    draft = db.query(CommunityGuideline).filter(CommunityGuideline.status == 'draft').first()
    if draft is None:
        last = db.query(func.max(CommunityGuideline.version)).scalar() or 0
        draft = CommunityGuideline(version=last + 1, status='draft')
        db.add(draft)
    draft.body, draft.change_note, draft.edited_by = body[:20000], (change_note or '').strip()[:500] or None, user.id
    db.commit()
    return draft


def approve_draft(db: Session, user) -> CommunityGuideline:
    draft = db.query(CommunityGuideline).filter(CommunityGuideline.status == 'draft').first()
    if draft is None:
        raise WorkflowError('There is no draft to approve.')
    for old in db.query(CommunityGuideline).filter(CommunityGuideline.status == 'in_force'):
        old.status = 'superseded'
    draft.status, draft.approved_by, draft.approved_at = 'in_force', user.id, datetime.utcnow()
    db.commit()
    return draft


def discard_draft(db: Session) -> int:
    draft = db.query(CommunityGuideline).filter(CommunityGuideline.status == 'draft').first()
    if draft is None:
        raise WorkflowError('There is no draft to discard.')
    version = draft.version
    db.delete(draft)
    db.commit()
    return version


def guideline_view(db: Session, g: CommunityGuideline | None, with_body: bool = True) -> dict | None:
    if g is None:
        return None
    view = {'id': g.id, 'version': g.version, 'status': g.status, 'change_note': g.change_note,
            'edited_by': _name(db, g.edited_by), 'approved_by': _name(db, g.approved_by),
            'approved_at': g.approved_at.isoformat() if g.approved_at else None,
            'updated_at': g.updated_at.isoformat() if g.updated_at else None}
    if with_body:
        view['body'] = g.body
    return view


# ── Relationship log ─────────────────────────────────────────────────────────

def save_contact(db: Session, user, contact: CommunityContact | None, **fields) -> CommunityContact:
    name = (fields.get('name') or (contact.name if contact else '') or '').strip()
    relation = fields.get('relation') or (contact.relation if contact else None)
    if not name:
        raise ValueError('Enter a name.')
    if relation not in RELATIONS:
        raise ValueError('Choose how this person relates to the community.')
    community_id = fields.get('community_id', contact.community_id if contact else None)
    if community_id and not db.get(Community, community_id):
        raise LookupError('Community not found.')
    contact = contact or CommunityContact(created_by=user.id)
    contact.name, contact.relation, contact.community_id = name[:120], relation, community_id or None
    if 'notes' in fields:
        contact.notes = (fields['notes'] or '').strip()[:2000] or None
    if 'last_contacted_on' in fields:
        contact.last_contacted_on = fields['last_contacted_on']
    db.add(contact)
    db.commit()
    return contact


def contacts(db: Session) -> list[dict]:
    names = dict(db.query(Community.id, Community.name))
    rows = db.query(CommunityContact).order_by(CommunityContact.name).all()
    return [{'id': c.id, 'name': c.name, 'relation': c.relation, 'community_id': c.community_id,
             'community': names.get(c.community_id), 'notes': c.notes,
             'last_contacted_on': c.last_contacted_on.isoformat() if c.last_contacted_on else None} for c in rows]


# ── Overview ─────────────────────────────────────────────────────────────────

def overview(db: Session, api_base: str, today: date) -> dict:
    communities = db.query(Community).order_by(Community.status, Community.name).all()
    # Anything whose link still counts (planned or done) is always listed, however old, so its results
    # and its Done/Cancel actions never disappear. Only cancelled activities drop off after 120 days.
    since = today - timedelta(days=120)
    activities = (db.query(CommunityActivity)
                  .filter(or_(CommunityActivity.status != 'cancelled', CommunityActivity.starts_on >= since))
                  .order_by(CommunityActivity.starts_on.desc(), CommunityActivity.id.desc()).all())
    codes = [c.code for c in communities] + [a.code for a in activities]
    counts = mk.results(db, codes)
    joins = _join_clicks(db, [c.code for c in communities])
    history = {}
    for row in (db.query(CommunityMemberCount)
                .order_by(CommunityMemberCount.as_of.desc(), CommunityMemberCount.id.desc())):
        history.setdefault(row.community_id, []).append(row)
    views = [community_view(db, c, counts, joins, history.get(c.id, []), api_base) for c in communities]
    names = {c.id: c.name for c in communities}
    in_force = db.query(CommunityGuideline).filter(CommunityGuideline.status == 'in_force').first()
    draft = db.query(CommunityGuideline).filter(CommunityGuideline.status == 'draft').first()
    versions = (db.query(CommunityGuideline).filter(CommunityGuideline.status != 'draft')
                .order_by(CommunityGuideline.version.desc()).all())
    active = [v for v in views if v['status'] == 'active']
    done = [a for a in activities if a.status == 'done']
    return {
        'today': today.isoformat(),
        'platforms': [{'key': k, 'label': v} for k, v in PLATFORMS.items()],
        'activity_kinds': [{'key': k, 'label': v} for k, v in ACTIVITY_KINDS.items()],
        'relations': [{'key': k, 'label': v} for k, v in RELATIONS.items()],
        'communities': views,
        'activities': [activity_view(a, counts, names, api_base) for a in activities],
        'totals': {
            'active_communities': len(active),
            'members_entered': sum(v['members']['count'] for v in active if v['members']),
            'communities_without_count': sum(1 for v in active if not v['members']),
            'signups': sum(counts[c]['signups'] for c in codes),
            'verified': sum(counts[c]['verified'] for c in codes),
            'join_clicks': sum(joins.values()),
            'upcoming_activities': sum(1 for a in activities if a.status == 'planned' and a.starts_on >= today),
            'attendance_entered': sum(a.attendance or 0 for a in done),
        },
        'guidelines': {'in_force': guideline_view(db, in_force), 'draft': guideline_view(db, draft),
                       'history': [guideline_view(db, v, with_body=False) for v in versions]},
    }


def go_target(db: Session, code: str, today: date):
    """What a tracked code points at: ('campaign'|'community'|'activity'|'partner', item), or None."""
    from backend.app.models.marketing import MarketingCampaign
    campaign = db.query(MarketingCampaign).filter(MarketingCampaign.code == code).first()
    if campaign:
        return ('campaign', campaign) if mk.display_status(campaign, today) == 'live' else None
    community = db.query(Community).filter(Community.code == code).first()
    if community:
        return ('community', community) if community.status == 'active' else None
    activity = db.query(CommunityActivity).filter(CommunityActivity.code == code).first()
    if activity:
        return ('activity', activity) if activity.status != 'cancelled' else None
    from backend.app.models.partner import Partner
    partner = db.query(Partner).filter(Partner.code == code).first()
    if partner:
        return ('partner', partner) if partner.stage == 'active' else None
    return None
