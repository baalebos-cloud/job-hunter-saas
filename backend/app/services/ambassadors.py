"""Marketing M3: campus ambassador programme.

Rules (each one is checked here, not only in the screen):
- The public application page accepts nothing until Legal approves the
  ``ambassador_applications`` sign-off (services/compliance.py). Withdrawing the
  approval closes it again; applications already received stay in the queue.
- Approving an application links it to the applicant's own verified, active
  Baalebos account (same email) and creates an ambassador code.
- A code attributes new sign-ups only while the ambassador is active and has
  finished every required training module. Before that the code does nothing.
- Progress in a term counts sign-ups referred with the code during the term whose
  accounts are verified and not suspended. The sign-up checks for duplicate
  devices and networks (services/account_integrity.py) apply as for everyone.
- Reward tiers are reached from those counts. Issuing a reward is a record made
  by staff; the app pays nothing.
"""
import re
import secrets
from datetime import date, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.models.ambassador import (Ambassador, AmbassadorApplication, AmbassadorReward, AmbassadorTerm,
                                           RewardTier, TrainingCompletion, TrainingModule)
from backend.app.models.referral import Referral
from backend.app.models.user import User
from backend.app.services import compliance
from backend.app.services.marketing import WorkflowError

FEATURE = 'ambassador_applications'
STATUSES = ('active', 'paused', 'ended')
_EMAIL = re.compile(r'^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$')
_URL = re.compile(r'^https://[^\s/]+\.[^\s]+$')


def applications_open(db: Session) -> bool:
    return compliance.feature_approved(db, FEATURE)


def _text(value, limit: int, what: str, required: bool = True, minimum: int = 1) -> str | None:
    text = (value or '').strip()
    if not text:
        if required:
            raise ValueError(f'{what} is required.')
        return None
    if len(text) < minimum:
        raise ValueError(f'{what} must be at least {minimum} characters.')
    if len(text) > limit:
        raise ValueError(f'{what} can be at most {limit} characters.')
    return text


def _name(db: Session, user_id):
    user = db.get(User, user_id) if user_id else None
    return (user.full_name or 'Staff member') if user else None


# ── Applications ────────────────────────────────────────────────────────────

def submit_application(db: Session, name, email, school, country, motivation, now: datetime) -> bool:
    """Store an application. Returns False (and stores nothing) when this email already
    has one waiting or is already an ambassador; the caller replies the same either way."""
    if not applications_open(db):
        raise LookupError('Ambassador applications are not open.')
    email = (email or '').strip().lower()
    if not _EMAIL.match(email) or len(email) > 254:
        raise ValueError('Enter a valid email address.')
    row = AmbassadorApplication(name=_text(name, 120, 'Your name'), email=email,
                                school=_text(school, 160, 'School or university'),
                                country=_text(country, 80, 'Country'),
                                motivation=_text(motivation, 2000, 'Why you want to join', minimum=30),
                                consent_at=now, status='new', created_at=now)
    waiting = db.query(AmbassadorApplication.id).filter(AmbassadorApplication.email == email,
                                                        AmbassadorApplication.status == 'new').first()
    member = (db.query(Ambassador.id).join(User, User.id == Ambassador.user_id)
              .filter(func.lower(User.email) == email).first())
    if waiting or member:
        return False
    db.add(row)
    db.commit()
    return True


def _new_code(db: Session) -> str:
    while True:
        code = f'amb-{secrets.token_hex(3)}'
        if not (db.query(Ambassador.id).filter(Ambassador.code == code).first()
                or db.query(User.id).filter(User.referral_code == code).first()):
            return code


def approve_application(db: Session, user, application: AmbassadorApplication) -> Ambassador:
    if application.status != 'new':
        raise WorkflowError('This application has already been reviewed.')
    account = db.query(User).filter(func.lower(User.email) == application.email).first()
    if not account or not account.is_verified or account.suspended_at:
        raise WorkflowError('No verified, active Baalebos account uses this email yet. Ask the applicant to sign up '
                            'and verify their email with the same address, then approve again.')
    if db.query(Ambassador.id).filter(Ambassador.user_id == account.id).first():
        raise WorkflowError('This person is already an ambassador.')
    ambassador = Ambassador(user_id=account.id, application_id=application.id, code=_new_code(db),
                            school=application.school, country=application.country, status='active',
                            approved_by=user.id)
    application.status, application.reviewed_by, application.reviewed_at = 'approved', user.id, datetime.utcnow()
    db.add(ambassador)
    db.commit()
    return ambassador


def decline_application(db: Session, user, application: AmbassadorApplication, note) -> None:
    if application.status != 'new':
        raise WorkflowError('This application has already been reviewed.')
    application.status, application.review_note = 'declined', _text(note, 1000, 'Note', required=False)
    application.reviewed_by, application.reviewed_at = user.id, datetime.utcnow()
    db.commit()


# ── Ambassadors and training ────────────────────────────────────────────────

def set_status(db: Session, ambassador: Ambassador, status: str) -> None:
    if status not in STATUSES:
        raise ValueError('Status must be active, paused or ended.')
    if ambassador.status == 'ended':
        raise WorkflowError('An ended ambassadorship cannot be changed. Approve a new application instead.')
    ambassador.status = status
    db.commit()


def _required_ids(db: Session) -> set[int]:
    return {i for (i,) in db.query(TrainingModule.id).filter(TrainingModule.required.is_(True),
                                                             TrainingModule.active.is_(True))}


def code_works(ambassador: Ambassador) -> bool:
    return ambassador.status == 'active' and ambassador.training_completed_at is not None


def record_completion(db: Session, user, ambassador: Ambassador, module: TrainingModule, day: date,
                      today: date) -> None:
    if ambassador.status == 'ended':
        raise WorkflowError('This ambassadorship has ended.')
    if not module.active:
        raise WorkflowError('This module is no longer in use.')
    if day > today:
        raise ValueError('The completion date cannot be in the future.')
    if db.query(TrainingCompletion.id).filter_by(ambassador_id=ambassador.id, module_id=module.id).first():
        raise WorkflowError('This module is already recorded as done.')
    db.add(TrainingCompletion(ambassador_id=ambassador.id, module_id=module.id, completed_on=day,
                              recorded_by=user.id))
    db.flush()
    required = _required_ids(db)
    done = {m for (m,) in db.query(TrainingCompletion.module_id).filter_by(ambassador_id=ambassador.id)}
    # Training counts as finished once every required module is done. Modules added later do not
    # switch off a code that already works.
    if ambassador.training_completed_at is None and required and required <= done:
        ambassador.training_completed_at = datetime.utcnow()
    db.commit()


def save_module(db: Session, user, module: TrainingModule | None, **fields) -> TrainingModule:
    values = {}
    if module is None or 'title' in fields:
        values['title'] = _text(fields.get('title'), 160, 'Title')
    if 'description' in fields:
        values['description'] = _text(fields['description'], 1000, 'Description', required=False)
    if 'url' in fields:
        url = (fields['url'] or '').strip() or None
        if url and not _URL.match(url):
            raise ValueError('The link must be a full https:// address.')
        values['url'] = url
    for key in ('required', 'active'):
        if fields.get(key) is not None:
            values[key] = bool(fields[key])
    # Everything is checked before anything is added, so a refused module never reaches the database.
    if module is None:
        module = TrainingModule(created_by=user.id, required=True, active=True,
                                position=(db.query(func.max(TrainingModule.position)).scalar() or 0) + 1)
        db.add(module)
    for key, value in values.items():
        setattr(module, key, value)
    db.commit()
    return module


# ── Terms, tiers, progress and rewards ──────────────────────────────────────

def save_term(db: Session, user, term: AmbassadorTerm | None, name, starts_on: date, ends_on: date,
              target_verified: int) -> AmbassadorTerm:
    name = _text(name, 80, 'Term name')
    if not starts_on or not ends_on or ends_on < starts_on:
        raise ValueError('The term must end on or after the day it starts.')
    if not 1 <= int(target_verified) <= 10000:
        raise ValueError('The target must be between 1 and 10,000 verified sign-ups.')
    overlap = db.query(AmbassadorTerm).filter(AmbassadorTerm.starts_on <= ends_on, AmbassadorTerm.ends_on >= starts_on)
    if term is not None:
        overlap = overlap.filter(AmbassadorTerm.id != term.id)
    if overlap.first():
        raise WorkflowError('These dates overlap another term. Terms cannot overlap.')
    if term is None:
        term = AmbassadorTerm(created_by=user.id)
        db.add(term)
    term.name, term.starts_on, term.ends_on, term.target_verified = name, starts_on, ends_on, int(target_verified)
    db.commit()
    return term


def save_tier(db: Session, user, tier: RewardTier | None, name, min_verified: int, reward) -> RewardTier:
    name = _text(name, 60, 'Badge name')
    if not 1 <= int(min_verified) <= 10000:
        raise ValueError('The threshold must be between 1 and 10,000 verified sign-ups.')
    clash = db.query(RewardTier).filter(RewardTier.min_verified == int(min_verified))
    if tier is not None:
        clash = clash.filter(RewardTier.id != tier.id)
    if clash.first():
        raise WorkflowError('Another tier already starts at this number.')
    if tier is None:
        tier = RewardTier(created_by=user.id)
        db.add(tier)
    tier.name, tier.min_verified, tier.reward = name, int(min_verified), _text(reward, 300, 'Reward')
    db.commit()
    return tier


def counts(db: Session, term: AmbassadorTerm | None) -> dict[int, dict]:
    """{ambassador_id: {'signups': n, 'verified': n}} for sign-ups referred with the code in the term."""
    if term is None:
        return {}
    start = datetime.combine(term.starts_on, datetime.min.time())
    end = datetime.combine(term.ends_on + timedelta(days=1), datetime.min.time())
    rows = (db.query(Referral.ambassador_id, User.is_verified, User.suspended_at)
            .join(User, User.id == Referral.referred_user_id)
            .filter(Referral.ambassador_id.isnot(None), Referral.created_at >= start, Referral.created_at < end))
    out: dict[int, dict] = {}
    for amb_id, verified, suspended in rows:
        entry = out.setdefault(amb_id, {'signups': 0, 'verified': 0})
        entry['signups'] += 1
        entry['verified'] += int(bool(verified) and suspended is None)
    return out


def tier_for(tiers: list[RewardTier], verified: int) -> RewardTier | None:
    reached = [t for t in tiers if verified >= t.min_verified]
    return max(reached, key=lambda t: t.min_verified) if reached else None


def issue_reward(db: Session, user, ambassador: Ambassador, term: AmbassadorTerm | None, tier: RewardTier | None,
                 description, issued_on: date, today: date) -> AmbassadorReward:
    if issued_on > today:
        raise ValueError('The date given cannot be in the future.')
    if tier is not None:
        if term is None:
            raise ValueError('Choose the term the tier was reached in.')
        verified = counts(db, term).get(ambassador.id, {}).get('verified', 0)
        if verified < tier.min_verified:
            raise WorkflowError(f'This ambassador has {verified} verified sign-ups in {term.name}; '
                                f'{tier.name} needs {tier.min_verified}.')
        if db.query(AmbassadorReward.id).filter_by(ambassador_id=ambassador.id, term_id=term.id,
                                                   tier_id=tier.id).first():
            raise WorkflowError(f'{tier.name} for {term.name} has already been given to this ambassador.')
        description = (description or '').strip() or tier.reward
    reward = AmbassadorReward(ambassador_id=ambassador.id, term_id=term.id if term else None,
                              tier_id=tier.id if tier else None,
                              description=_text(description, 300, 'What was given'), issued_on=issued_on,
                              issued_by=user.id)
    db.add(reward)
    db.commit()
    return reward


# ── Sign-up attribution (called from routes/auth.py) ────────────────────────

def attribute(db: Session, new_user: User, code: str) -> bool:
    """Record a referral for an ambassador code. Only a working code (active, trained) counts."""
    ambassador = db.query(Ambassador).filter(Ambassador.code == code.strip().lower()[:24]).first()
    if not ambassador or not code_works(ambassador) or ambassador.user_id == new_user.id:
        return False
    if db.query(Referral.id).filter(Referral.referred_email == new_user.email).first():
        return False
    db.add(Referral(referrer_id=ambassador.user_id, referred_email=new_user.email, referred_user_id=new_user.id,
                    status='pending', ambassador_id=ambassador.id))
    db.commit()
    return True


# ── The console payload ─────────────────────────────────────────────────────

def _term(db: Session, term_id: int | None, today: date) -> AmbassadorTerm | None:
    if term_id:
        return db.get(AmbassadorTerm, term_id)
    current = (db.query(AmbassadorTerm).filter(AmbassadorTerm.starts_on <= today, AmbassadorTerm.ends_on >= today)
               .first())
    return current or db.query(AmbassadorTerm).order_by(AmbassadorTerm.starts_on.desc()).first()


def overview(db: Session, today: date, frontend: str, with_people: bool, term_id: int | None = None) -> dict:
    term = _term(db, term_id, today)
    tiers = db.query(RewardTier).order_by(RewardTier.min_verified).all()
    modules = db.query(TrainingModule).order_by(TrainingModule.position, TrainingModule.id).all()
    required = {m.id for m in modules if m.required and m.active}
    done: dict[int, dict[int, date]] = {}
    for c in db.query(TrainingCompletion):
        done.setdefault(c.ambassador_id, {})[c.module_id] = c.completed_on
    tally = counts(db, term)
    ambassadors = db.query(Ambassador).order_by(Ambassador.created_at).all()
    users = {u.id: u for u in db.query(User).filter(User.id.in_([a.user_id for a in ambassadors] or [-1]))}
    rewards = db.query(AmbassadorReward).order_by(AmbassadorReward.issued_on.desc(), AmbassadorReward.id.desc()).all()
    term_names = {t.id: t.name for t in db.query(AmbassadorTerm)}
    tier_names = {t.id: t.name for t in tiers}
    base = frontend.rstrip('/')

    def label(a: Ambassador) -> str:
        user = users.get(a.user_id)
        if with_people and user:
            return user.full_name or user.email
        return f'Ambassador {a.id}'

    rows = []
    for a in ambassadors:
        got = tally.get(a.id, {'signups': 0, 'verified': 0})
        reached = tier_for(tiers, got['verified'])
        modules_done = done.get(a.id, {})
        row = {'id': a.id, 'name': label(a), 'school': a.school, 'country': a.country, 'status': a.status,
               'trained': a.training_completed_at is not None, 'code_works': code_works(a),
               'training_done': len(required & set(modules_done)), 'training_required': len(required),
               'completions': {str(k): v.isoformat() for k, v in modules_done.items()},
               'signups': got['signups'], 'verified': got['verified'],
               'target_pct': round(got['verified'] * 100 / term.target_verified) if term else None,
               'tier': reached.name if reached else None,
               'rewards': [{'id': r.id, 'description': r.description, 'issued_on': r.issued_on.isoformat(),
                            'term': term_names.get(r.term_id), 'tier': tier_names.get(r.tier_id),
                            'issued_by': _name(db, r.issued_by) if with_people else None}
                           for r in rewards if r.ambassador_id == a.id]}
        if with_people:
            row['email'] = users[a.user_id].email if a.user_id in users else None
            row['code'] = a.code
            row['link'] = f'{base}/?ref={a.code}' if code_works(a) else None
        rows.append(row)
    leaderboard = sorted((r for r in rows if r['status'] != 'paused' and (r['verified'] or r['signups'])),
                         key=lambda r: (-r['verified'], -r['signups'], r['id']))

    payload = {
        'today': today.isoformat(),
        'applications_open': applications_open(db),
        'signoff_status': compliance.signoff_view(db, FEATURE)['status'],
        'term': ({'id': term.id, 'name': term.name, 'starts_on': term.starts_on.isoformat(),
                  'ends_on': term.ends_on.isoformat(), 'target_verified': term.target_verified} if term else None),
        'terms': [{'id': t.id, 'name': t.name, 'starts_on': t.starts_on.isoformat(), 'ends_on': t.ends_on.isoformat(),
                   'target_verified': t.target_verified}
                  for t in db.query(AmbassadorTerm).order_by(AmbassadorTerm.starts_on.desc())],
        'tiers': [{'id': t.id, 'name': t.name, 'min_verified': t.min_verified, 'reward': t.reward} for t in tiers],
        'modules': [{'id': m.id, 'title': m.title, 'description': m.description, 'url': m.url,
                     'required': m.required, 'active': m.active} for m in modules],
        'ambassadors': rows,
        'leaderboard': [{'rank': i + 1, 'id': r['id'], 'name': r['name'], 'school': r['school'],
                         'verified': r['verified'], 'signups': r['signups'], 'tier': r['tier'],
                         'target_pct': r['target_pct']} for i, r in enumerate(leaderboard)],
        'totals': {'active': sum(1 for a in ambassadors if a.status == 'active'),
                   'working_codes': sum(1 for a in ambassadors if code_works(a)),
                   'verified': sum(v['verified'] for v in tally.values()),
                   'signups': sum(v['signups'] for v in tally.values()),
                   'waiting': db.query(AmbassadorApplication).filter_by(status='new').count(),
                   'rewards_in_term': sum(1 for r in rewards if term and r.term_id == term.id)},
    }
    if with_people:
        apps = (db.query(AmbassadorApplication).order_by(AmbassadorApplication.status != 'new',
                                                         AmbassadorApplication.created_at.desc()).limit(200).all())
        payload['applications'] = [
            {'id': a.id, 'name': a.name, 'email': a.email, 'school': a.school, 'country': a.country,
             'motivation': a.motivation, 'status': a.status, 'review_note': a.review_note,
             'reviewed_by': _name(db, a.reviewed_by), 'created_at': a.created_at.isoformat(),
             'has_account': bool(db.query(User.id).filter(func.lower(User.email) == a.email,
                                                          User.is_verified.is_(True)).first())}
            for a in apps]
    return payload
