"""Privacy request queue: who can handle requests, the three ways in, the legal clock,
extensions, refusals, one-time data downloads, erasure that cancels a paid plan in
Stripe first, reminders and retention."""
import re
import secrets
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.database import Base, get_db
from backend.app.main import app
from backend.app.models.privacy_request import PrivacyRequest, PrivacyRequestEvent
from backend.app.models.registry import import_all_models
from backend.app.models.subscription import Subscription
from backend.app.models.user import User
from backend.app.services import privacy_requests as svc
from backend.app.services import security_events
from backend.app.services.auth_service import create_access_token

GC, PRIVACY, COUNSEL, VIEWER, PM = ('gc@example.com', 'privacy@example.com', 'counsel@example.com',
                                    'viewer@example.com', 'pm@example.com')
SEEKER, PAYER = 'seeker@example.com', 'payer@example.com'
BASE, MINE = '/api/v1/console/privacy/requests', '/api/v1/privacy/requests'


@pytest.fixture
def ctx(monkeypatch):
    import_all_models()
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    staff = dict(hashed_password=secrets.token_urlsafe(), is_verified=True, totp_enabled_at=datetime.utcnow())
    db.add_all([User(email=GC, full_name='Grace Head', role='general_counsel', **staff),
                User(email=PRIVACY, full_name='Pat Privacy', role='privacy_officer', **staff),
                User(email=COUNSEL, full_name='Lee Counsel', role='legal_counsel', **staff),
                User(email=VIEWER, full_name='Val Viewer', role='legal_viewer', **staff),
                User(email=PM, full_name='Pam Product', role='product_manager', **staff),
                User(email=SEEKER, full_name='Sam Seeker', hashed_password=secrets.token_urlsafe(), is_verified=True),
                User(email=PAYER, full_name='Pia Payer', hashed_password=secrets.token_urlsafe(), is_verified=True)])
    db.commit()
    db.add(Subscription(user_id=db.query(User).filter_by(email=PAYER).one().id, plan='pro', status='active',
                        stripe_customer_id='cus_test', stripe_sub_id='sub_test'))
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    monkeypatch.setattr(security_events, '_session', Session)
    monkeypatch.setattr('backend.app.database.SessionLocal', Session)
    monkeypatch.setattr('backend.app.core.rate_limit.hit', lambda *a, **k: (True, 0))
    monkeypatch.setattr('backend.app.routes.privacy.hit', lambda *a, **k: (True, 0))
    sent = []
    monkeypatch.setattr('backend.app.services.support._deliver',
                        lambda to, subject, body, **k: sent.append({'to': to, 'subject': subject, 'body': body}) or True)
    yield TestClient(app), db, sent
    app.dependency_overrides.clear(); db.close(); engine.dispose()


def auth(email):
    return {'Authorization': 'Bearer ' + create_access_token({'sub': email})}


def uid(db, email):
    return db.query(User).filter_by(email=email).one().id


def token_in(mail):
    return re.search(r'token=([\w-]+)', mail['body']).group(1)


def test_only_privacy_handlers_reach_the_queue(ctx):
    client, _, _ = ctx
    for who in (GC, PRIVACY, COUNSEL):
        assert client.get(BASE, headers=auth(who)).status_code == 200, who
    for who in (VIEWER, PM, SEEKER):
        assert client.get(BASE, headers=auth(who)).status_code == 403, who


def test_profile_request_starts_the_clock_and_blocks_duplicates(ctx):
    client, db, sent = ctx
    res = client.post(MINE, json={'kind': 'access'}, headers=auth(SEEKER))
    assert res.status_code == 201
    req = db.query(PrivacyRequest).one()
    assert req.status == 'verified' and req.source == 'profile'
    assert req.due_on == req.verified_at.date() + timedelta(days=30)
    assert sent[-1]['to'] == SEEKER and 'PR-0001' in sent[-1]['body']
    assert client.post(MINE, json={'kind': 'access'}, headers=auth(SEEKER)).status_code == 409
    assert client.post(MINE, json={'kind': 'rectification'}, headers=auth(SEEKER)).status_code == 422  # needs details
    mine = client.get(f'{MINE}/mine', headers=auth(SEEKER)).json()['items']
    assert [m['ref'] for m in mine] == ['PR-0001'] and mine[0]['status'] == 'verified'
    queue = client.get(BASE, headers=auth(PRIVACY)).json()
    assert queue['summary']['open'] == 1 and SEEKER not in str(queue) and queue['items'][0]['requester'].startswith('s***@')
    timeline = client.get(f"{BASE}/{queue['items'][0]['id']}/timeline", headers=auth(PRIVACY)).json()['events']
    assert all(e['by'] is None for e in timeline) and 'Sam' not in str(timeline)  # never the requester's name


def test_public_request_needs_email_confirmation(ctx):
    client, db, sent = ctx
    unknown = client.post(f'{MINE}/public', json={'email': 'nobody@example.org', 'kind': 'access'})
    known = client.post(f'{MINE}/public', json={'email': SEEKER, 'kind': 'erasure'})
    assert unknown.status_code == known.status_code == 202 and unknown.json() == known.json()  # no account enumeration
    reqs = db.query(PrivacyRequest).order_by(PrivacyRequest.id).all()
    assert all(r.status == 'awaiting_verification' and r.due_on is None for r in reqs)
    assert client.get(BASE, headers=auth(PRIVACY)).json()['summary'] == {
        'open': 0, 'due_soon': 0, 'overdue': 0, 'awaiting_verification': 2, 'closed_90_days': 0}
    raw = token_in([m for m in sent if m['to'] == SEEKER][-1])
    assert client.post(f'{MINE}/verify', json={'token': raw}).status_code == 200
    req = db.query(PrivacyRequest).filter_by(kind='erasure').one()
    assert req.status == 'verified' and req.user_id == uid(db, SEEKER) and req.verify_token_hash is None
    assert client.post(f'{MINE}/verify', json={'token': raw}).status_code == 409  # one use only
    other = db.query(PrivacyRequest).filter_by(kind='access').one()
    other.verify_expires_at = datetime.utcnow() - timedelta(minutes=1)
    db.commit()
    raw2 = token_in([m for m in sent if m['to'] == 'nobody@example.org'][-1])
    assert client.post(f'{MINE}/verify', json={'token': raw2}).status_code == 409


def test_extension_once_with_reason_and_refusal_wipes_personal_data(ctx):
    client, db, sent = ctx
    client.post(MINE, json={'kind': 'objection', 'details': 'Please stop the weekly job emails.'}, headers=auth(SEEKER))
    req = db.query(PrivacyRequest).one()
    due = req.due_on
    assert client.post(f'{BASE}/{req.id}/extend', json={'reason': 'short'}, headers=auth(PRIVACY)).status_code == 422
    assert client.post(f'{BASE}/{req.id}/extend', json={'reason': 'We need to check backups held by a supplier.'},
                       headers=auth(PRIVACY)).status_code == 200
    db.refresh(req)
    assert req.due_on == due + timedelta(days=60) and 'supplier' in sent[-1]['body'] and sent[-1]['to'] == SEEKER
    assert client.post(f'{BASE}/{req.id}/extend', json={'reason': 'Another reason that is long enough.'},
                       headers=auth(PRIVACY)).status_code == 409
    assert client.post(f'{BASE}/{req.id}/assign', json={'owner_id': uid(db, PM)}, headers=auth(PRIVACY)).status_code == 422
    assert client.post(f'{BASE}/{req.id}/assign', json={'owner_id': uid(db, COUNSEL)},
                       headers=auth(PRIVACY)).json()['status'] == 'in_progress'
    res = client.post(f'{BASE}/{req.id}/refuse', json={'reason': 'We could not confirm this request came from you.'},
                      headers=auth(PRIVACY))
    assert res.status_code == 200 and res.json()['status'] == 'refused'
    db.refresh(req)
    assert req.email is None and req.details is None and req.subject_hash and req.closed_at
    assert sent[-1]['to'] == SEEKER and 'could not confirm' in sent[-1]['body']
    actions = [e.action for e in db.query(PrivacyRequestEvent).order_by(PrivacyRequestEvent.id)]
    assert actions == ['received', 'extended', 'assigned', 'refused']
    assert client.post(f'{BASE}/{req.id}/complete', json={'note': 'x'}, headers=auth(PRIVACY)).status_code == 409


def test_access_request_sends_a_one_time_download(ctx):
    client, db, sent = ctx
    client.post(MINE, json={'kind': 'access'}, headers=auth(SEEKER))
    req = db.query(PrivacyRequest).one()
    assert client.post(f'{BASE}/{req.id}/complete', json={}, headers=auth(PRIVACY)).status_code == 200
    mail = sent[-1]
    assert mail['to'] == SEEKER and '/privacy/download?token=' in mail['body']
    raw = token_in(mail)
    first = client.post(f'{MINE}/download', json={'token': raw})
    assert first.status_code == 200 and SEEKER in first.text
    assert client.post(f'{MINE}/download', json={'token': raw}).status_code == 409


def test_erasure_cancels_the_paid_plan_in_stripe_first(ctx, monkeypatch):
    import stripe
    client, db, sent = ctx
    cancelled = []
    monkeypatch.setattr(stripe, 'api_key', 'sk_test_dummy')
    monkeypatch.setattr(stripe.Subscription, 'cancel', lambda sid, **k: cancelled.append(sid))
    client.post(MINE, json={'kind': 'erasure'}, headers=auth(PAYER))
    req = db.query(PrivacyRequest).one()
    assert client.get(BASE, headers=auth(PRIVACY)).json()['items'][0]['paid_plan'] == {
        'plan': 'pro', 'status': 'active', 'in_stripe': True}
    assert client.post(f'{BASE}/{req.id}/complete', json={}, headers=auth(PRIVACY)).status_code == 200
    assert cancelled == ['sub_test']
    assert db.query(User).filter_by(email=PAYER).first() is None
    db.refresh(req)
    assert req.status == 'completed' and req.user_id is None and req.email is None
    assert sent[-1]['to'] == PAYER and 'not be charged again' in sent[-1]['body']


def test_erasure_stops_when_stripe_cannot_cancel(ctx, monkeypatch):
    import stripe
    client, db, _ = ctx

    def fail(sid, **k):
        raise RuntimeError('stripe down')
    monkeypatch.setattr(stripe, 'api_key', 'sk_test_dummy')
    monkeypatch.setattr(stripe.Subscription, 'cancel', fail)
    client.post(MINE, json={'kind': 'erasure'}, headers=auth(PAYER))
    req = db.query(PrivacyRequest).one()
    res = client.post(f'{BASE}/{req.id}/complete', json={}, headers=auth(PRIVACY))
    assert res.status_code == 502 and 'nothing was deleted' in res.json()['detail']
    db.expire_all()
    assert db.query(User).filter_by(email=PAYER).one() and db.get(PrivacyRequest, req.id).status == 'verified'
    # The self-service delete is protected the same way.
    assert client.delete('/api/v1/profile/me', headers=auth(PAYER)).status_code == 502
    monkeypatch.setattr(stripe, 'api_key', '')
    assert 'Stripe is not configured' in client.delete('/api/v1/profile/me', headers=auth(PAYER)).json()['detail']
    assert db.query(User).filter_by(email=PAYER).one()


def test_requests_without_an_account_need_a_note(ctx):
    client, db, sent = ctx
    res = client.post(BASE, json={'email': 'walkin@example.org', 'kind': 'access', 'details': 'Letter received'},
                      headers=auth(PRIVACY))
    assert res.status_code == 201 and res.json()['has_account'] is False and res.json()['source'] == 'staff'
    rid = res.json()['id']
    assert client.post(f'{BASE}/{rid}/complete', json={}, headers=auth(PRIVACY)).status_code == 422
    ok = client.post(f'{BASE}/{rid}/complete', json={'note': 'We hold no data about this email address.'},
                     headers=auth(PRIVACY))
    assert ok.status_code == 200 and 'hold no data' in sent[-1]['body'] and 'download' not in sent[-1]['body']
    future = (date.today() + timedelta(days=1)).isoformat()
    assert client.post(BASE, json={'email': 'x@example.org', 'kind': 'access', 'received_on': future},
                       headers=auth(PRIVACY)).status_code == 422


def test_reminders_once_per_deadline_and_retention(ctx):
    client, db, sent = ctx
    client.post(MINE, json={'kind': 'access'}, headers=auth(SEEKER))
    req = db.query(PrivacyRequest).one()
    now = datetime.combine(req.due_on - timedelta(days=6), datetime.min.time())
    sent.clear()
    assert svc.send_reminders(db, now) == 3            # unassigned: everyone who handles requests
    assert {m['to'] for m in sent} == {GC, PRIVACY, COUNSEL}
    assert svc.send_reminders(db, now) == 0            # once per threshold
    req.owner_id = uid(db, COUNSEL)
    db.commit()
    assert svc.send_reminders(db, now + timedelta(days=5)) == 1 and sent[-1]['to'] == COUNSEL
    # Retention: closed after three years and unconfirmed after 30 days are deleted.
    old = PrivacyRequest(kind='access', source='profile', status='completed', received_at=datetime(2020, 1, 1),
                         closed_at=datetime(2020, 1, 2))
    stale = PrivacyRequest(kind='access', source='public', status='awaiting_verification',
                           received_at=datetime.utcnow() - timedelta(days=31))
    db.add_all([old, stale]); db.commit()
    assert svc.purge(db) == {'closed': 1, 'unverified': 1, 'expired_links': 0}
    assert db.query(PrivacyRequest).count() == 1


def test_erasing_a_handler_keeps_their_requests(ctx):
    from backend.app.services.privacy import erase_user
    client, db, _ = ctx
    client.post(MINE, json={'kind': 'access'}, headers=auth(SEEKER))
    req = db.query(PrivacyRequest).one()
    client.post(f'{BASE}/{req.id}/assign', json={'owner_id': uid(db, COUNSEL)}, headers=auth(PRIVACY))
    erase_user(db, db.query(User).filter_by(email=COUNSEL).one())
    db.refresh(req)
    assert req.owner_id is None and req.status == 'in_progress'
