"""Marketing M4: partnerships and collaborations.

* One pipeline: prospect, contacted, in talks, agreed, active, ended. Staff move
  partners between the first three freely. Moving to "agreed" opens a
  partner-agreement matter in Legal (or reuses one that is still open). A partner
  can only go "active" once that matter is closed, and only someone with
  ``marketing:approve`` (Head of Marketing) can make it active. "Ended" is final.
* Every partner has an owner and an optional next follow-up date; a date in the
  past on a partner that has not ended is flagged as overdue.
* Results are counted, never typed in: the partner's tracked link
  /api/v1/go/<code> (only while active) and sign-ups whose utm_campaign is the
  partner's code. A joint campaign links the partner to an M1 campaign, so the
  campaign's results show on the partner and the partner on the campaign.
* The contact person's name, email and phone are personal data. They, the notes
  and the history are only returned to ``partners:manage``. Readers get the
  pipeline and the counts.
"""
from __future__ import annotations

import re
from datetime import date, datetime

from sqlalchemy.orm import Session

from backend.app.models.legal_matter import LegalMatter
from backend.app.models.marketing import MarketingCampaign
from backend.app.models.partner import Partner, PartnerEvent
from backend.app.models.user import User
from backend.app.services import legal_matters
from backend.app.services import marketing as mk
from backend.app.services.marketing import WorkflowError

KINDS = {'student_org': 'Student organisation', 'influencer': 'Influencer', 'promo_partner': 'Promotional partner',
         'institution': 'Institution', 'other': 'Other'}
STAGES = {'prospect': 'Prospect', 'contacted': 'Contacted', 'in_talks': 'In talks', 'agreed': 'Agreed',
          'active': 'Active', 'ended': 'Ended'}
EARLY = ('prospect', 'contacted', 'in_talks')
_EMAIL = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
_PHONE = re.compile(r'^\+?[0-9 ()\-]{6,40}$')


def _clean(text, limit: int):
    text = (text or '').strip()
    return text[:limit] if text else None


def _event(db: Session, partner: Partner, action: str, user_id, note: str | None = None):
    db.add(PartnerEvent(partner_id=partner.id, user_id=user_id, action=action, note=note))


def _contact(fields: dict) -> dict:
    out = {}
    if 'contact_name' in fields:
        out['contact_name'] = _clean(fields['contact_name'], 120)
    if 'contact_email' in fields:
        email = _clean(fields['contact_email'], 254)
        if email and not _EMAIL.match(email):
            raise ValueError('Enter a valid email address for the contact person.')
        out['contact_email'] = email.lower() if email else None
    if 'contact_phone' in fields:
        phone = _clean(fields['contact_phone'], 40)
        if phone and not _PHONE.match(phone):
            raise ValueError('Enter the phone number with digits only (a leading + is fine).')
        out['contact_phone'] = phone
    return out


def _owner(db: Session, owner_id, fallback: int) -> int:
    if not owner_id:
        return fallback
    from backend.app.dependencies.roles import has_permission
    person = db.get(User, owner_id)
    if not person or person.suspended_at or not has_permission(db, person, 'partners:manage'):
        raise ValueError('The owner must be a partnerships team member.')
    return person.id


def _campaign(db: Session, campaign_id):
    if not campaign_id:
        return None
    campaign = db.get(MarketingCampaign, campaign_id)
    if not campaign:
        raise LookupError('Campaign not found.')
    if campaign.status == 'cancelled':
        raise WorkflowError('That campaign was cancelled.')
    return campaign.id


# ── Partners ─────────────────────────────────────────────────────────────────

def create_partner(db: Session, user, name: str, kind: str, summary=None, owner_id=None, next_follow_up=None,
                   campaign_id=None, **contact) -> Partner:
    name = (name or '').strip()
    if not name:
        raise ValueError('Give the partner a name.')
    if kind not in KINDS:
        raise ValueError('Choose the kind of partner.')
    details = _contact(contact)
    partner = Partner(code=mk.unique_code(db, mk.slug(name)), name=name[:160], kind=kind, stage='prospect',
                      summary=_clean(summary, 1000), owner_id=_owner(db, owner_id, user.id),
                      next_follow_up=next_follow_up, campaign_id=_campaign(db, campaign_id), created_by=user.id,
                      **details)
    db.add(partner)
    db.flush()
    _event(db, partner, 'added', user.id)
    db.commit()
    return partner


def update_partner(db: Session, user, partner: Partner, **fields) -> list[str]:
    if partner.stage == 'ended':
        raise WorkflowError('This partnership has ended.')
    changed = []
    if fields.get('name') is not None:
        name = fields['name'].strip()
        if not name:
            raise ValueError('Give the partner a name.')
        if name[:160] != partner.name:
            partner.name, changed = name[:160], changed + ['name']
    if fields.get('kind') is not None:
        if fields['kind'] not in KINDS:
            raise ValueError('Choose the kind of partner.')
        if fields['kind'] != partner.kind:
            partner.kind, changed = fields['kind'], changed + ['kind']
    if 'summary' in fields:
        summary = _clean(fields['summary'], 1000)
        if summary != partner.summary:
            partner.summary, changed = summary, changed + ['summary']
    if 'owner_id' in fields:
        # No owner chosen means "Me" (the person saving), as when the partner was added.
        owner_id = _owner(db, fields['owner_id'] or user.id, partner.owner_id)
        if owner_id != partner.owner_id:
            partner.owner_id, changed = owner_id, changed + ['owner']
    if 'next_follow_up' in fields and fields['next_follow_up'] != partner.next_follow_up:
        partner.next_follow_up, changed = fields['next_follow_up'], changed + ['next_follow_up']
    if 'campaign_id' in fields:
        campaign_id = _campaign(db, fields['campaign_id'])
        if campaign_id != partner.campaign_id:
            partner.campaign_id, changed = campaign_id, changed + ['campaign']
    for key, value in _contact(fields).items():
        if value != getattr(partner, key):
            setattr(partner, key, value)
            changed.append(key)
    if changed:
        db.commit()
    return changed


def add_note(db: Session, user, partner: Partner, note: str) -> None:
    text = _clean(note, 4000)
    if not text:
        raise ValueError('Write a note.')
    _event(db, partner, 'note', user.id, text)
    db.commit()


def _matter_open(db: Session, partner: Partner) -> LegalMatter | None:
    matter = db.get(LegalMatter, partner.legal_matter_id) if partner.legal_matter_id else None
    return matter if matter and matter.status != 'closed' else None


def move(db: Session, user, partner: Partner, stage: str, note: str | None = None,
         can_approve: bool = False) -> LegalMatter | None:
    """Move a partner to another stage. Returns the Legal matter opened by this move, if any."""
    if stage not in STAGES:
        raise ValueError('Unknown stage.')
    current = partner.stage
    if stage == current:
        raise WorkflowError(f'This partner is already {STAGES[stage].lower()}.')
    if current == 'ended':
        raise WorkflowError('This partnership has ended.')
    note = _clean(note, 1000)
    opened = None
    if stage == 'ended':
        if not note:
            raise ValueError('Say why the partnership ended.')
        partner.ended_reason = note
    elif stage in EARLY:
        if current == 'active':
            raise WorkflowError('An active partnership can only be ended.')
    elif stage == 'agreed':
        if current == 'active':
            raise WorkflowError('An active partnership can only be ended.')
        if not _matter_open(db, partner):
            owner = db.get(User, partner.owner_id) if partner.owner_id else None
            text = (f'Partner agreement for review before the partnership goes live.\n'
                    f'Partner type: {KINDS.get(partner.kind, partner.kind)}.\n'
                    f'Marketing owner: {(owner.full_name or "Team member") if owner else "not set"}.\n'
                    f'Partner ref: P-{partner.id:04d} (Team console > Marketing > Partnerships).')
            if partner.summary:
                text += f'\nAbout the partnership: {partner.summary}'
            opened = legal_matters.create(db, user, 'partner_agreement', f'Partner agreement: {partner.name}'[:200],
                                          counterparty=partner.name, note=text)
            partner.legal_matter_id = opened.id
    elif stage == 'active':
        if current != 'agreed':
            raise WorkflowError('A partner goes live from "Agreed", after Legal has reviewed the agreement.')
        if not can_approve:
            raise PermissionError('Only the Head of Marketing can make a partnership active.')
        matter = db.get(LegalMatter, partner.legal_matter_id) if partner.legal_matter_id else None
        if not matter:
            raise WorkflowError('There is no Legal matter for this agreement. Move the partner back to "In talks" '
                                'and then to "Agreed" to open one.')
        if matter.status != 'closed':
            raise WorkflowError(f'Legal is still reviewing the agreement ({legal_matters.ref(matter)}).')
        partner.activated_by, partner.activated_at = user.id, datetime.utcnow()
    partner.stage, partner.stage_changed_at = stage, datetime.utcnow()
    _event(db, partner, 'stage', user.id, f'{STAGES[current]} → {STAGES[stage]}' + (f': {note}' if note else ''))
    if opened:
        _event(db, partner, 'legal', user.id, f'Opened {legal_matters.ref(opened)} in Legal matters.')
    db.commit()
    return opened


# ── Views ────────────────────────────────────────────────────────────────────

def _name(db: Session, user_id):
    if not user_id:
        return None
    person = db.get(User, user_id)
    return (person.full_name or 'Team member') if person else None


def _legal(db: Session, partner: Partner) -> dict | None:
    matter = db.get(LegalMatter, partner.legal_matter_id) if partner.legal_matter_id else None
    if not matter:
        return None
    return {'ref': legal_matters.ref(matter), 'status': matter.status,
            'status_label': legal_matters.STATUSES.get(matter.status, matter.status),
            'closed_on': matter.closed_at.date().isoformat() if matter.closed_at else None}


def partner_view(db: Session, p: Partner, today: date, counts: dict, campaigns: dict, api_base: str,
                 with_people: bool) -> dict:
    campaign = campaigns.get(p.campaign_id)
    view = {
        'id': p.id, 'ref': f'P-{p.id:04d}', 'code': p.code, 'name': p.name, 'kind': p.kind,
        'kind_label': KINDS.get(p.kind, p.kind), 'stage': p.stage, 'summary': p.summary,
        'owner_id': p.owner_id, 'owner': _name(db, p.owner_id),
        'next_follow_up': p.next_follow_up.isoformat() if p.next_follow_up else None,
        'overdue_days': (today - p.next_follow_up).days
        if p.next_follow_up and p.next_follow_up < today and p.stage != 'ended' else 0,
        'legal': _legal(db, p),
        'campaign': {'id': campaign.id, 'name': campaign.name, 'status': mk.display_status(campaign, today),
                     'results': counts.get(campaign.code)} if campaign else None,
        'link': f"{api_base.rstrip('/')}/api/v1/go/{p.code}" if p.stage == 'active' else None,
        'results': counts.get(p.code, {'clicks': 0, 'signups': 0, 'verified': 0, 'paid': 0}),
        'activated_by': _name(db, p.activated_by), 'activated_at': p.activated_at.isoformat() if p.activated_at else None,
        'ended_reason': p.ended_reason,
        'stage_changed_at': p.stage_changed_at.isoformat() if p.stage_changed_at else None,
    }
    if with_people:
        view['contact'] = {'name': p.contact_name, 'email': p.contact_email, 'phone': p.contact_phone}
        events = (db.query(PartnerEvent).filter(PartnerEvent.partner_id == p.id)
                  .order_by(PartnerEvent.at.desc(), PartnerEvent.id.desc()).limit(50).all())
        view['history'] = [{'at': e.at.isoformat(), 'by': _name(db, e.user_id), 'action': e.action, 'note': e.note}
                           for e in events]
    return view


def owners(db: Session) -> list[dict]:
    """People a partner can be assigned to (anyone whose role has partners:manage)."""
    from backend.app.models.security import RbacPermission
    roles = [r for (r,) in db.query(RbacPermission.role).filter(RbacPermission.permission == 'partners:manage')]
    people = (db.query(User).filter(User.role.in_(roles), User.suspended_at.is_(None))
              .order_by(User.full_name).all()) if roles else []
    return [{'id': u.id, 'name': u.full_name or 'Team member'} for u in people]


def overview(db: Session, api_base: str, today: date, with_people: bool) -> dict:
    partners = db.query(Partner).order_by(Partner.stage_changed_at.desc(), Partner.id.desc()).all()
    campaign_ids = {p.campaign_id for p in partners if p.campaign_id}
    campaigns = {c.id: c for c in db.query(MarketingCampaign).filter(MarketingCampaign.id.in_(campaign_ids))} \
        if campaign_ids else {}
    codes = [p.code for p in partners] + [c.code for c in campaigns.values()]
    counts = mk.results(db, codes)
    views = [partner_view(db, p, today, counts, campaigns, api_base, with_people) for p in partners]
    live = [v for v in views if v['stage'] == 'active']
    return {
        'today': today.isoformat(),
        'kinds': [{'key': k, 'label': v} for k, v in KINDS.items()],
        'stages': [{'key': k, 'label': v} for k, v in STAGES.items()],
        'partners': views,
        'campaigns': [{'id': c.id, 'name': c.name} for c in
                      db.query(MarketingCampaign).filter(MarketingCampaign.status != 'cancelled')
                      .order_by(MarketingCampaign.created_at.desc()).limit(100)],
        'totals': {
            'in_pipeline': sum(1 for v in views if v['stage'] in EARLY + ('agreed',)),
            'active': len(live),
            'with_legal': sum(1 for v in views if v['stage'] == 'agreed' and v['legal']
                              and v['legal']['status'] != 'closed'),
            'overdue': sum(1 for v in views if v['overdue_days'] > 0),
            'clicks': sum(v['results']['clicks'] for v in views),
            'signups': sum(v['results']['signups'] for v in views),
            'verified': sum(v['results']['verified'] for v in views),
        },
    }


def partners_by_campaign(db: Session) -> dict[int, list[str]]:
    out: dict[int, list[str]] = {}
    for campaign_id, name in (db.query(Partner.campaign_id, Partner.name)
                              .filter(Partner.campaign_id.isnot(None), Partner.stage != 'ended')
                              .order_by(Partner.name)):
        out.setdefault(campaign_id, []).append(name)
    return out
