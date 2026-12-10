"""Marketing M3: campus ambassador programme. The public page is closed until Legal signs
it off; approved applicants are linked to their own verified account; a code counts only
once the ambassador is active and trained; progress counts verified, non-suspended
sign-ups in the term; rewards are records; readers see no names; erasure removes the
person's own records."""
import secrets
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.database import Base, get_db
from backend.app.main import app
from backend.app.models.ambassador import Ambassador, AmbassadorApplication, AmbassadorReward
from backend.app.models.referral import Referral
from backend.app.models.registry import import_all_models
from backend.app.models.user import User
from backend.app.services import security_events
from backend.app.services.auth_service import create_access_token

HEAD, LEAD, MGR, ANALYST, PM, GC = ('head@example.com', 'lead@example.com', 'mgr@example.com', 'analyst@example.com',
                                    'pm@example.com', 'gc@example.com')
BASE = '/api/v1/console/ambassadors'
APPLY = '/api/v1/ambassadors/apply'
TODAY = datetime.utcnow().date()
PASSWORD = 'Correct-Horse-Battery-9!'
FORM = {'name': 'Ada Student', 'email': 'Ada.Student@Example.org', 'school': 'University of Lagos', 'country': 'Nigeria',
        'motivation': 'I run the careers club and want to help classmates find their first remote job.',
        'privacy_ack': True}


@pytest.fixture
def ctx(monkeypatch):
    import_all_models()
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    staff = dict(hashed_password=secrets.token_urlsafe(), is_verified=True, totp_enabled_at=datetime.utcnow())
    db.add_all([User(email=HEAD, full_name='Hana Head', role='head_of_marketing', **staff),
                User(email=LEAD, full_name='Lee Lead', role='ambassador_lead', **staff),
                User(email=MGR, full_name='Max Manager', role='marketing_manager', **staff),
                User(email=ANALYST, full_name='Ada Analyst', role='growth_analyst', **staff),
                User(email=PM, full_name='Pam Product', role='product_manager', **staff),
                User(email=GC, full_name='Gail Counsel', role='general_counsel', **staff)])
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    monkeypatch.setattr(security_events, '_session', Session)
    monkeypatch.setattr('backend.app.database.SessionLocal', Session)
    monkeypatch.setattr('backend.app.core.rate_limit.hit', lambda *a, **k: (True, 0))
    monkeypatch.setattr('backend.app.routes.ambassadors.hit', lambda *a, **k: (True, 0))
    monkeypatch.setattr('backend.app.routes.auth.send_verification_email', lambda **k: True)
    monkeypatch.setattr('backend.app.routes.auth.send_welcome_email', lambda **k: True)
    audit = []
    monkeypatch.setattr('backend.app.routes.ambassadors.record_event',
                        lambda action, actor=None, details=None, trace_id=None: audit.append((action, details)))
    yield TestClient(app), db, audit
    app.dependency_overrides.clear(); db.close(); engine.dispose()


def auth(email):
    return {'Authorization': 'Bearer ' + create_access_token({'sub': email})}


_ip = iter(range(10, 250))


def signup(client, db, email, ref=None, verify=True):
    body = {'email': email, 'password': PASSWORD, 'full_name': email.split('@')[0].title(), 'ref_code': ref}
    r = client.post('/api/v1/auth/signup', json=body, headers={'X-Forwarded-For': f'198.51.100.{next(_ip)}'})
    assert r.status_code == 201, r.text
    user = db.query(User).filter(User.email == email.lower()).one()
    user.is_verified = verify
    db.commit()
    return user


def open_applications(client):
    r = client.post('/api/v1/console/compliance/signoffs/ambassador_applications/approve', json={'note': 'Privacy notice updated'},
                    headers=auth(GC))
    assert r.status_code == 200, r.text
    return r.json()


def approved_ambassador(client, db):
    open_applications(client)
    client.post(APPLY, json=FORM)
    signup(client, db, 'ada.student@example.org')
    app_id = db.query(AmbassadorApplication).one().id
    r = client.post(f'{BASE}/applications/{app_id}/approve', headers=auth(LEAD))
    assert r.status_code == 200, r.text
    return db.query(Ambassador).one()


def train(client, ambassador):
    data = client.post(f'{BASE}/modules', json={'title': 'Programme basics', 'url': 'https://learn.example.org/basics'},
                       headers=auth(LEAD)).json()
    module = data['modules'][-1]
    r = client.post(f"{BASE}/{ambassador.id}/training/{module['id']}", json={'completed_on': TODAY.isoformat()},
                    headers=auth(LEAD))
    assert r.status_code == 200, r.text
    return r.json()


def test_public_page_is_closed_until_legal_signs_it_off(ctx):
    client, db, audit = ctx
    assert client.get(APPLY).json() == {'open': False}
    assert client.post(APPLY, json=FORM).status_code == 404
    signoffs = client.get('/api/v1/console/compliance/signoffs', headers=auth(GC)).json()['features']
    feature = next(f for f in signoffs if f['feature'] == 'ambassador_applications')
    assert feature['status'] == 'pending' and feature['usage'] == '0 applications received.'
    assert 'privacy notice' in feature['text']['pending']
    # Marketing cannot open it.
    assert client.post('/api/v1/console/compliance/signoffs/ambassador_applications/approve', json={},
                       headers=auth(HEAD)).status_code == 403
    open_applications(client)
    assert client.get(APPLY).json() == {'open': True}
    assert client.post(APPLY, json={**FORM, 'privacy_ack': False}).status_code == 422
    assert client.post(APPLY, json={**FORM, 'motivation': 'Too short'}).status_code == 422
    assert client.post(APPLY, json={**FORM, 'email': 'not-an-email'}).status_code == 422
    first = client.post(APPLY, json=FORM)
    again = client.post(APPLY, json={**FORM, 'email': 'ada.student@example.org'})   # same person, other case
    bot = client.post(APPLY, json={**FORM, 'email': 'bot@example.org', 'website': 'http://spam.example'})
    assert first.status_code == again.status_code == bot.status_code == 202
    assert first.json() == again.json() == bot.json()
    assert [a.email for a in db.query(AmbassadorApplication)] == ['ada.student@example.org']
    # Withdrawing closes the page; what was received stays.
    r = client.post('/api/v1/console/compliance/signoffs/ambassador_applications/withdraw',
                    json={'note': 'Pausing for review'}, headers=auth(GC))
    assert r.status_code == 200
    assert client.post(APPLY, json={**FORM, 'email': 'late@example.org'}).status_code == 404
    assert db.query(AmbassadorApplication).count() == 1
    assert all('example.org' not in str(d) for _, d in audit)


def test_access_and_personal_data(ctx):
    client, db, _ = ctx
    approved_ambassador(client, db)
    for who, code in ((HEAD, 200), (LEAD, 200), (MGR, 200), (ANALYST, 200), (PM, 403)):
        assert client.get(BASE, headers=auth(who)).status_code == code, who
    full = client.get(BASE, headers=auth(LEAD)).json()
    assert full['can_manage'] and full['applications'][0]['email'] == 'ada.student@example.org'
    assert full['ambassadors'][0]['name'] == 'Ada.Student' and full['ambassadors'][0]['code'].startswith('amb-')
    reader = client.get(BASE, headers=auth(ANALYST))
    assert 'applications' not in reader.json() and reader.json()['can_manage'] is False
    assert 'ada.student' not in reader.text.lower() and 'amb-' not in reader.text
    assert reader.json()['ambassadors'][0]['name'] == 'Ambassador 1'
    for who in (MGR, ANALYST):
        assert client.post(f'{BASE}/modules', json={'title': 'X'}, headers=auth(who)).status_code == 403
        assert client.post(f'{BASE}/terms', json={'name': 'T', 'starts_on': TODAY.isoformat(),
                                                  'ends_on': TODAY.isoformat(), 'target_verified': 5},
                           headers=auth(who)).status_code == 403


def test_approval_needs_the_applicants_own_verified_account(ctx):
    client, db, audit = ctx
    open_applications(client)
    client.post(APPLY, json=FORM)
    app_id = db.query(AmbassadorApplication).one().id
    r = client.post(f'{BASE}/applications/{app_id}/approve', headers=auth(LEAD))
    assert r.status_code == 409 and 'sign up' in r.json()['detail']
    signup(client, db, 'ada.student@example.org', verify=False)
    assert client.post(f'{BASE}/applications/{app_id}/approve', headers=auth(LEAD)).status_code == 409
    db.query(User).filter_by(email='ada.student@example.org').one().is_verified = True
    db.commit()
    assert client.post(f'{BASE}/applications/{app_id}/approve', headers=auth(LEAD)).status_code == 200
    assert client.post(f'{BASE}/applications/{app_id}/approve', headers=auth(LEAD)).status_code == 409
    # A second application from someone already an ambassador is not stored.
    client.post(APPLY, json=FORM)
    assert db.query(AmbassadorApplication).count() == 1
    client.post(APPLY, json={**FORM, 'email': 'other@example.org', 'name': 'Other'})
    other = db.query(AmbassadorApplication).filter_by(email='other@example.org').one()
    assert client.post(f'{BASE}/applications/{other.id}/decline', json={'note': 'Not enrolled'},
                       headers=auth(LEAD)).status_code == 200
    assert client.post(f'{BASE}/applications/{other.id}/approve', headers=auth(LEAD)).status_code == 409
    assert {'ambassadors.application_approved', 'ambassadors.application_declined'} <= {a for a, _ in audit}
    assert all('Not enrolled' not in str(d) and 'example.org' not in str(d) for _, d in audit)


def test_code_works_only_when_active_and_trained(ctx):
    client, db, _ = ctx
    amb = approved_ambassador(client, db)
    signup(client, db, 'early@example.org', ref=amb.code)
    assert db.query(Referral).count() == 0                          # not trained yet: the code does nothing
    data = client.get(BASE, headers=auth(LEAD)).json()['ambassadors'][0]
    assert data['code_works'] is False and data['link'] is None
    module = client.post(f'{BASE}/modules', json={'title': 'Programme basics'}, headers=auth(LEAD)).json()['modules'][0]
    future = (TODAY + timedelta(days=1)).isoformat()
    assert client.post(f"{BASE}/{amb.id}/training/{module['id']}", json={'completed_on': future},
                       headers=auth(LEAD)).status_code == 422
    assert client.post(f'{BASE}/modules', json={'title': 'Bad link', 'url': 'http://x.example'},
                       headers=auth(LEAD)).status_code == 422
    data = client.post(f"{BASE}/{amb.id}/training/{module['id']}", json={'completed_on': TODAY.isoformat()},
                       headers=auth(LEAD)).json()['ambassadors'][0]
    assert data['code_works'] is True and data['link'].endswith(f'/?ref={amb.code}')
    assert client.post(f"{BASE}/{amb.id}/training/{module['id']}", json={'completed_on': TODAY.isoformat()},
                       headers=auth(LEAD)).status_code == 409
    signup(client, db, 'friend@example.org', ref=amb.code.upper())
    ref = db.query(Referral).one()
    assert ref.ambassador_id == amb.id and ref.referrer_id == amb.user_id
    # Adding a new required module later does not switch off a working code.
    client.post(f'{BASE}/modules', json={'title': 'New module'}, headers=auth(LEAD))
    assert client.get(BASE, headers=auth(LEAD)).json()['ambassadors'][0]['code_works'] is True
    # Paused: the code stops counting.
    client.post(f'{BASE}/{amb.id}/status', json={'status': 'paused'}, headers=auth(LEAD))
    signup(client, db, 'paused@example.org', ref=amb.code)
    assert db.query(Referral).count() == 1
    client.post(f'{BASE}/{amb.id}/status', json={'status': 'ended'}, headers=auth(LEAD))
    assert client.post(f'{BASE}/{amb.id}/status', json={'status': 'active'}, headers=auth(LEAD)).status_code == 409


def test_targets_leaderboard_and_rewards(ctx):
    client, db, audit = ctx
    amb = approved_ambassador(client, db)
    train(client, amb)
    r = client.post(f'{BASE}/terms', json={'name': 'Spring term', 'starts_on': (TODAY - timedelta(days=10)).isoformat(),
                                           'ends_on': (TODAY + timedelta(days=80)).isoformat(), 'target_verified': 4},
                    headers=auth(LEAD))
    assert r.status_code == 201
    term = r.json()['term']
    assert client.post(f'{BASE}/terms', json={'name': 'Overlap', 'starts_on': TODAY.isoformat(),
                                              'ends_on': TODAY.isoformat(), 'target_verified': 4},
                       headers=auth(LEAD)).status_code == 409
    assert client.post(f'{BASE}/tiers', json={'name': 'Bronze', 'min_verified': 2, 'reward': 'Certificate'},
                       headers=auth(LEAD)).status_code == 201
    tiers = client.post(f'{BASE}/tiers', json={'name': 'Silver', 'min_verified': 5, 'reward': 'One month of Pro'},
                        headers=auth(LEAD)).json()['tiers']
    bronze, silver = tiers[0], tiers[1]
    for email, verified in (('v1@example.org', True), ('v2@example.org', True), ('v3@example.org', True),
                            ('u1@example.org', False)):
        signup(client, db, email, ref=amb.code, verify=verified)
    db.query(User).filter_by(email='v3@example.org').one().suspended_at = datetime.utcnow()
    db.commit()
    data = client.get(BASE, headers=auth(ANALYST)).json()
    row = data['ambassadors'][0]
    assert (row['signups'], row['verified'], row['target_pct'], row['tier']) == (4, 2, 50, 'Bronze')
    assert data['leaderboard'][0]['verified'] == 2 and data['totals']['verified'] == 2
    reward = {'term_id': term['id'], 'tier_id': silver['id'], 'issued_on': TODAY.isoformat()}
    r = client.post(f'{BASE}/{amb.id}/rewards', json=reward, headers=auth(LEAD))
    assert r.status_code == 409 and 'needs 5' in r.json()['detail']
    r = client.post(f'{BASE}/{amb.id}/rewards', json={**reward, 'tier_id': bronze['id']}, headers=auth(LEAD))
    assert r.status_code == 201
    assert r.json()['ambassadors'][0]['rewards'][0]['description'] == 'Certificate'
    assert client.post(f'{BASE}/{amb.id}/rewards', json={**reward, 'tier_id': bronze['id']},
                       headers=auth(LEAD)).status_code == 409
    assert client.post(f'{BASE}/{amb.id}/rewards', json={'issued_on': TODAY.isoformat()},
                       headers=auth(LEAD)).status_code == 422
    assert client.post(f'{BASE}/{amb.id}/rewards', json={'description': 'Shout-out in the newsletter',
                                                        'issued_on': TODAY.isoformat()},
                       headers=auth(LEAD)).status_code == 201
    assert db.query(AmbassadorReward).count() == 2
    assert {'ambassadors.term_added', 'ambassadors.tier_added', 'ambassadors.reward_recorded'} <= {a for a, _ in audit}


def test_erasure(ctx):
    client, db, _ = ctx
    amb = approved_ambassador(client, db)
    train(client, amb)
    client.post(f'{BASE}/{amb.id}/rewards', json={'description': 'Thank-you card', 'issued_on': TODAY.isoformat()},
                headers=auth(LEAD))
    from backend.app.services.privacy import erase_user, export_user_data
    person = db.get(User, amb.user_id)
    export = export_user_data(db, person)
    assert export['ambassador']['ambassadorship']['code'] == amb.code
    assert export['ambassador']['applications'][0]['school'] == 'University of Lagos'
    assert 'review_note' not in export['ambassador']['applications'][0]
    erase_user(db, person, requested_by='test')
    db.expire_all()
    assert db.query(Ambassador).count() == 0 and db.query(AmbassadorApplication).count() == 0
    assert db.query(AmbassadorReward).count() == 0
    # Erasing a staff member keeps programme records but clears their id.
    client.post(APPLY, json={**FORM, 'email': 'b@example.org'})
    application = db.query(AmbassadorApplication).one()
    client.post(f'{BASE}/applications/{application.id}/decline', json={}, headers=auth(LEAD))
    erase_user(db, db.query(User).filter_by(email=LEAD).one(), requested_by='test')
    db.expire_all()
    assert db.query(AmbassadorApplication).one().reviewed_by is None


def test_ambassador_sign_ups_earn_no_personal_cash_reward(ctx):
    """Codex P1 on #114: an upgrade by someone who joined through an ambassador code must not
    pay the personal referral programme's cash reward or count toward its tiers and leaderboard."""
    from backend.app.routes.referral import convert_referral
    client, db, _ = ctx
    amb = approved_ambassador(client, db)
    train(client, amb)
    personal = client.get('/api/v1/referral/stats', headers=auth('ada.student@example.org')).json()['ref_code']
    via_ambassador = signup(client, db, 'campus@example.org', ref=amb.code)
    via_personal = signup(client, db, 'neighbour@example.org', ref=personal)
    assert db.query(Referral).count() == 2
    convert_referral(via_ambassador.id, 'pro', db)
    convert_referral(via_personal.id, 'pro', db)
    db.commit()
    amb_ref = db.query(Referral).filter(Referral.ambassador_id == amb.id).one()
    own_ref = db.query(Referral).filter(Referral.ambassador_id.is_(None)).one()
    assert amb_ref.status == 'converted' and amb_ref.plan_converted == 'pro' and amb_ref.reward_amount == 0
    assert own_ref.status == 'converted' and own_ref.reward_amount > 0
    stats = client.get('/api/v1/referral/stats', headers=auth('ada.student@example.org')).json()
    assert stats['total'] == 1 and stats['converted'] == 1
    assert stats['total_earned'] == stats['pending_payout'] == own_ref.reward_amount
    board = client.get('/api/v1/referral/leaderboard').json()
    assert [row['converted'] for row in board] == [1]
