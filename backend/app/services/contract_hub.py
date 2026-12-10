"""Contract & hourly work hub (see models/contract_hub.py).

Rules that keep it honest:

* Members see a platform only when it is ``live`` **and** ``verified``, and only
  while the hub switch is on. Admins can preview the hub while it is off.
* Verifying needs a note saying where the facts were checked (the platform's own
  pages). It records who verified it and when.
* Editing any member-facing wording un-verifies the platform and takes it back
  to draft, so changed facts are checked again before members see them.
* The hub can't be switched on while no platform is live and verified.
"""
import re
from datetime import date, datetime, timedelta
from urllib.parse import urlparse

from sqlalchemy import func

from backend.app.models.contract_hub import HUB_FLAG, PAY_TYPES, STATUSES, ContractPlatform, SiteFlag
from backend.app.models.growth import GrowthCounter
from backend.app.services.marketing import WorkflowError

CLICK_PREFIX = 'contract_click:'
SLUG_RE = re.compile(r'^[a-z0-9][a-z0-9-]{1,38}[a-z0-9]$')
# Changing any of these changes what members read, so the facts must be checked again.
WORDING = ('name', 'label', 'headline', 'description', 'facts', 'pay_type', 'url', 'is_referral', 'disclaimer')
LIMITS = {'name': 80, 'label': 40, 'headline': 160, 'description': 1000, 'disclaimer': 300,
          'verification_note': 500}


def hub_enabled(db) -> bool:
    row = db.get(SiteFlag, HUB_FLAG)
    return bool(row and row.enabled)


def visible(db):
    return (db.query(ContractPlatform)
            .filter(ContractPlatform.status == 'live', ContractPlatform.verified.is_(True))
            .order_by(ContractPlatform.sort_order, ContractPlatform.name).all())


def public(p: ContractPlatform) -> dict:
    return {'slug': p.slug, 'name': p.name, 'label': p.label, 'headline': p.headline,
            'description': p.description, 'facts': list(p.facts or []), 'pay_type': p.pay_type, 'url': p.url,
            'is_referral': p.is_referral, 'disclaimer': p.disclaimer}


def admin_view(p: ContractPlatform, clicks: int) -> dict:
    return {**public(p), 'id': p.id, 'status': p.status, 'verified': p.verified,
            'verification_note': p.verification_note, 'verified_at': p.verified_at.isoformat() if p.verified_at else None,
            'sort_order': p.sort_order, 'shown_to_members': p.status == 'live' and p.verified,
            'clicks_30d': clicks, 'updated_at': p.updated_at.isoformat() if p.updated_at else None}


def clicks_30d(db, today: date) -> dict:
    rows = (db.query(GrowthCounter.kind, func.sum(GrowthCounter.count))
            .filter(GrowthCounter.kind.like(CLICK_PREFIX + '%'), GrowthCounter.day >= today - timedelta(days=29))
            .group_by(GrowthCounter.kind).all())
    return {kind[len(CLICK_PREFIX):]: int(total or 0) for kind, total in rows}


def overview(db, today: date) -> dict:
    clicks = clicks_30d(db, today)
    platforms = (db.query(ContractPlatform)
                 .order_by(ContractPlatform.sort_order, ContractPlatform.name).all())
    return {'enabled': hub_enabled(db), 'pay_types': list(PAY_TYPES),
            'platforms': [admin_view(p, clicks.get(p.slug, 0)) for p in platforms],
            'shown_to_members': sum(1 for p in platforms if p.status == 'live' and p.verified)}


def _text(value, field: str, required: bool) -> str | None:
    if value is not None and not isinstance(value, str):
        raise ValueError(f'{field.replace("_", " ").capitalize()} must be text.')
    value = (value or '').strip()
    if not value:
        if required:
            raise ValueError(f'{field.replace("_", " ").capitalize()} is required.')
        return None
    if len(value) > LIMITS[field]:
        raise ValueError(f'{field.replace("_", " ").capitalize()} must be {LIMITS[field]} characters or fewer.')
    return value


def _url(value) -> str:
    value = (value or '').strip()
    parsed = urlparse(value)
    if parsed.scheme != 'https' or not parsed.netloc or len(value) > 500:
        raise ValueError('Link must be a full https:// address.')
    return value


def _facts(value) -> list:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > 4:
        raise ValueError('Add up to 4 short facts.')
    out = []
    for fact in value:
        fact = (fact or '').strip() if isinstance(fact, str) else None
        if fact is None or len(fact) > 40:
            raise ValueError('Each fact must be text of 40 characters or fewer.')
        if fact:
            out.append(fact)
    return out


def _clean(fields: dict, creating: bool) -> dict:
    out = {}
    for field in ('name', 'headline', 'description'):
        if creating or field in fields:
            out[field] = _text(fields.get(field), field, required=True)
    for field in ('label', 'disclaimer'):
        if field in fields:
            out[field] = _text(fields.get(field), field, required=False)
    if out.get('label') is None and ('label' in fields or creating):
        out['label'] = 'Referral opportunity' if fields.get('is_referral') else 'Partner opportunity'
    if creating or 'url' in fields:
        out['url'] = _url(fields.get('url'))
    if 'facts' in fields:
        out['facts'] = _facts(fields.get('facts'))
    if 'pay_type' in fields or creating:
        pay = fields.get('pay_type') or 'hourly'
        if pay not in PAY_TYPES:
            raise ValueError('Pay type must be one of: ' + ', '.join(PAY_TYPES) + '.')
        out['pay_type'] = pay
    if 'is_referral' in fields:
        out['is_referral'] = bool(fields.get('is_referral'))
    if 'sort_order' in fields:
        try:
            out['sort_order'] = max(0, min(int(fields.get('sort_order')), 10000))
        except (TypeError, ValueError):
            raise ValueError('Order must be a whole number.') from None
    return out


def create(db, fields: dict) -> ContractPlatform:
    slug = (fields.get('slug') or '').strip().lower()
    if not SLUG_RE.match(slug):
        raise ValueError('Short name must be 3-40 lowercase letters, numbers or hyphens.')
    if db.query(ContractPlatform).filter(ContractPlatform.slug == slug).first():
        raise WorkflowError('A platform with that short name already exists.')
    data = _clean(fields, creating=True)
    platform = ContractPlatform(slug=slug, status='draft', verified=False, facts=data.pop('facts', []), **data)
    db.add(platform)
    db.commit()
    db.refresh(platform)
    return platform


def update(db, platform: ContractPlatform, fields: dict) -> tuple[ContractPlatform, bool]:
    """Returns the platform and whether member-facing wording changed (which un-verifies it)."""
    data = _clean(fields, creating=False)
    changed = any(field in WORDING and getattr(platform, field) != value for field, value in data.items())
    for field, value in data.items():
        setattr(platform, field, value)
    if changed and platform.verified:
        platform.verified, platform.verified_at, platform.verified_by_id = False, None, None
        platform.verification_note, platform.status = None, 'draft'
    db.commit()
    db.refresh(platform)
    return platform, changed


def verify(db, platform: ContractPlatform, user, note) -> ContractPlatform:
    platform.verification_note = _text(note, 'verification_note', required=True)
    platform.verified, platform.verified_at, platform.verified_by_id = True, datetime.utcnow(), user.id
    db.commit()
    db.refresh(platform)
    return platform


def unverify(db, platform: ContractPlatform) -> ContractPlatform:
    platform.verified, platform.verified_at, platform.verified_by_id = False, None, None
    platform.status = 'draft'
    db.commit()
    db.refresh(platform)
    return platform


def set_status(db, platform: ContractPlatform, status: str) -> ContractPlatform:
    if status not in STATUSES:
        raise ValueError('Status must be draft or live.')
    if status == 'live' and not platform.verified:
        raise WorkflowError('Verify the facts before making this platform live.')
    platform.status = status
    db.commit()
    db.refresh(platform)
    return platform


def set_enabled(db, user, enabled: bool) -> bool:
    if enabled and not visible(db):
        raise WorkflowError('Make at least one verified platform live before showing the hub to members.')
    row = db.get(SiteFlag, HUB_FLAG)
    if row is None:
        row = SiteFlag(key=HUB_FLAG)
        db.add(row)
    row.enabled, row.updated_by_id = bool(enabled), user.id
    db.commit()
    return row.enabled
