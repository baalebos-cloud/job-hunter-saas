"""Complimentary plans: the owner gives an account Pro or Enterprise for a set time.
The grant never changes the account's subscription, so a paying customer keeps
what they pay for; it is audited, expires on its own, can be revoked, and does
not make the account a team owner."""
import secrets
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.database import Base, get_db, get_read_db
from backend.app.main import app
from backend.app.models.complimentary import ComplimentaryPlan
from backend.app.models.registry import import_all_models
from backend.app.models.subscription import Subscription
from backend.app.models.user import User
from backend.app.services import security_events
from backend.app.services.auth_service import create_access_token

OWNER, TESTER, PAYING, STAFF = 'owner@example.com', 'tester@example.com', 'paying@example.com', 'pm@example.com'
CHROME = {'user-agent': 'Mozilla/5.0 (Macintosh) AppleWebKit/605.1.15 Safari/605.1.15'}


@pytest.fixture
def ctx(monkeypatch):
    import_all_models()
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    now = datetime.utcnow()
    db.add_all([User(id=1, email=OWNER, full_name='Olu Owner', role='super_admin', is_verified=True,
                     totp_enabled_at=now, hashed_password=secrets.token_urlsafe()),
                User(id=2, email=TESTER, full_name='Tayo Tester', is_verified=True, hashed_password='x'),
                User(id=3, email=PAYING, is_verified=True, hashed_password='x'),
                User(id=4, email=STAFF, role='product_manager', is_verified=True, totp_enabled_at=now,
                     hashed_password='x'),
                Subscription(user_id=3, plan='enterprise', status='active', stripe_sub_id='sub_test_1')])
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_read_db] = lambda: db
    monkeypatch.setattr(security_events, '_session', Session)
    monkeypatch.setattr('backend.app.database.SessionLocal', Session)
    monkeypatch.setattr('backend.app.core.rate_limit.hit', lambda *a, **k: (True, 0))
    events = []
    monkeypatch.setattr(security_events, 'record',
                        lambda name, request=None, user=None, details=None, **k: events.append((name, details)))
    yield TestClient(app), db, events
    app.dependency_overrides.clear(); db.close(); engine.dispose()


def auth(email):
    return {'Authorization': 'Bearer ' + create_access_token({'sub': email}), **CHROME}


def grant(client, user_id, plan='pro', days=30, reason='QA analyst test account', who=OWNER):
    return client.post(f'/api/v1/admin/users/{user_id}/complimentary-plan',
                       json={'plan': plan, 'days': days, 'reason': reason}, headers=auth(who))


def status(client, email):
    return client.get('/api/v1/billing/status', headers=auth(email)).json()


def test_owner_grants_a_complimentary_plan_and_it_is_audited(ctx):
    client, db, events = ctx
    assert status(client, TESTER)['plan'] == 'free'
    r = grant(client, 2, 'pro', 30)
    assert r.status_code == 200, r.text
    s = status(client, TESTER)
    assert s['plan'] == 'pro' and s['is_pro'] is True and s['scans_limit'] == -1
    assert s['complimentary']['plan'] == 'pro' and s['paid_plan'] == 'free' and s['price_monthly'] == 0
    name, details = events[-1]
    assert name == 'admin.complimentary_plan_granted'
    assert details['target_user_id'] == 2 and details['plan'] == 'pro' and details['days'] == 30
    assert details['reason'] == 'QA analyst test account'
    sub = db.query(Subscription).filter_by(user_id=2).first()
    assert sub is None or sub.plan == 'free'                 # no subscription was created or changed


def test_grant_needs_a_reason_a_valid_plan_and_period(ctx):
    client, _, _ = ctx
    assert grant(client, 2, reason=' ').status_code == 422
    assert grant(client, 2, plan='free').status_code == 422
    assert grant(client, 2, days=0).status_code == 422
    assert grant(client, 2, days=366).status_code == 422
    assert grant(client, 1).status_code == 400               # not on your own account
    assert grant(client, 999).status_code == 404


def test_only_the_owner_can_grant(ctx):
    client, _, _ = ctx
    assert grant(client, 2, who=STAFF).status_code == 403
    assert grant(client, 2, who=TESTER).status_code == 403


def test_paying_customers_keep_what_they_pay_for(ctx):
    client, db, _ = ctx
    assert grant(client, 3, 'pro', 30).status_code == 200   # lower than what they pay for: no effect
    s = status(client, PAYING)
    assert s['plan'] == 'enterprise' and s['complimentary'] is None and s['paid_plan'] == 'enterprise'
    client.delete('/api/v1/admin/users/3/complimentary-plan', headers=auth(OWNER))
    sub = db.query(Subscription).filter_by(user_id=3).one()
    assert (sub.plan, sub.status, sub.stripe_sub_id) == ('enterprise', 'active', 'sub_test_1')
    assert status(client, PAYING)['plan'] == 'enterprise'


def test_plan_ends_on_its_own_and_can_be_revoked(ctx):
    client, db, events = ctx
    grant(client, 2, 'enterprise', 7)
    assert status(client, TESTER)['plan'] == 'enterprise'
    row = db.query(ComplimentaryPlan).one()
    row.expires_at = datetime.utcnow() - timedelta(seconds=1)
    db.commit()
    assert status(client, TESTER)['plan'] == 'free'

    grant(client, 2, 'pro', 7)
    assert status(client, TESTER)['plan'] == 'pro'
    r = client.delete('/api/v1/admin/users/2/complimentary-plan', headers=auth(OWNER))
    assert r.status_code == 200 and events[-1][0] == 'admin.complimentary_plan_revoked'
    assert status(client, TESTER)['plan'] == 'free'
    assert client.delete('/api/v1/admin/users/2/complimentary-plan', headers=auth(OWNER)).status_code == 404


def test_a_new_grant_replaces_the_current_one(ctx):
    client, db, _ = ctx
    grant(client, 2, 'pro', 7)
    grant(client, 2, 'enterprise', 30)
    rows = db.query(ComplimentaryPlan).order_by(ComplimentaryPlan.id).all()
    assert rows[0].revoked_at is not None and rows[1].revoked_at is None
    assert status(client, TESTER)['plan'] == 'enterprise'


def test_complimentary_enterprise_does_not_make_a_team_owner(ctx):
    client, _, _ = ctx
    grant(client, 2, 'enterprise', 30)
    r = client.post('/api/v1/team/invites', json={'email': 'friend@example.com'}, headers=auth(TESTER))
    assert r.status_code == 403
    assert client.get('/api/v1/team', headers=auth(TESTER)).json()['can_manage'] is False


def test_users_list_shows_the_grant(ctx):
    client, _, _ = ctx
    grant(client, 2, 'pro', 30)
    from backend.app.services import admin_console
    db = ctx[1]
    item = next(u for u in admin_console.list_users(db)['items'] if u['id'] == 2)
    assert item['plan'] == 'pro' and item['paid_plan'] == 'free'
    assert item['complimentary']['plan'] == 'pro' and item['complimentary']['reason'] == 'QA analyst test account'
