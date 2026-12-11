"""Slack for staff: the invite link in the staff invitation email, the channel
chosen for each department, new staff added to it when they accept or join
Slack, moved when their department changes, removed with their role, signed
events only, and plain-language problems for the owner. Slack is faked."""
import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.core.config import settings
from backend.app.database import Base, get_db
from backend.app.main import app
from backend.app.models.registry import import_all_models
from backend.app.models.slack_staff import SlackMembership
from backend.app.models.user import User
from backend.app.services import security_events
from backend.app.services import slack_staff as svc
from backend.app.services.auth_service import create_access_token
from backend.app.services.staff_invitations import invitation_message

OWNER, NEW, QA = 'owner@example.com', 'new.hire@example.com', 'qa@example.com'
CHROME = {'user-agent': 'Mozilla/5.0 (Macintosh) AppleWebKit/605.1.15 Safari/605.1.15'}
LINK = 'https://join.slack.com/t/baaleebos/shared_invite/zt-sample'
SECRET = 'test-signing-secret'


class FakeSlack:
    """A tiny Slack workspace: members by email, channels, who is in each."""

    def __init__(self):
        self.people = {}                                    # email -> slack id
        self.channels = {'C_QA': ('qa', False), 'C_ENG': ('engineering', True), 'C_GEN': ('general', False)}
        self.members = {c: set() for c in self.channels}
        self.bot_in = {'C_GEN'}                             # private channels need the bot invited first
        self.calls = []

    def __call__(self, method, **p):
        self.calls.append((method, p))
        if method == 'conversations.list':
            return {'ok': True, 'channels': [{'id': k, 'name': n, 'is_private': priv, 'is_member': k in self.bot_in}
                                             for k, (n, priv) in self.channels.items()]}
        if method == 'users.lookupByEmail':
            if p['email'] not in self.people:
                raise svc.SlackError('users_not_found')
            return {'ok': True, 'user': {'id': self.people[p['email']]}}
        if method == 'conversations.join':
            self.bot_in.add(p['channel'])
            return {'ok': True}
        if method == 'conversations.invite':
            if p['channel'] not in self.bot_in:
                raise svc.SlackError('not_in_channel')
            if p['users'] in self.members[p['channel']]:
                raise svc.SlackError('already_in_channel')
            self.members[p['channel']].add(p['users'])
            return {'ok': True}
        if method == 'conversations.kick':
            self.members[p['channel']].discard(p['user'])
            return {'ok': True}
        if method == 'chat.postMessage':
            return {'ok': True}
        raise AssertionError(method)


@pytest.fixture
def ctx(monkeypatch):
    import_all_models()
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    staff = dict(hashed_password=secrets.token_urlsafe(), is_verified=True, totp_enabled_at=datetime.utcnow())
    db.add_all([User(email=OWNER, full_name='Olu Owner', role='super_admin', is_admin=True, **staff),
                User(email=QA, full_name='Quinn Analyst', role='qa_analyst', **staff),
                User(email=NEW, full_name='Nia Newhire', **staff)])
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    monkeypatch.setattr(security_events, '_session', Session)
    monkeypatch.setattr('backend.app.database.SessionLocal', Session)
    monkeypatch.setattr('backend.app.core.rate_limit.hit', lambda *a, **k: (True, 0))
    monkeypatch.setattr(settings, 'SLACK_BOT_TOKEN', 'xoxb-test')
    monkeypatch.setattr(settings, 'SLACK_SIGNING_SECRET', SECRET)
    fake = FakeSlack()
    monkeypatch.setattr(svc, 'call', fake)
    sent = []
    monkeypatch.setattr('backend.app.services.staff_invitations.send', lambda *a, **k: sent.append((a, k)) or True)
    monkeypatch.setattr('backend.app.services.role_emails.send_role_change', lambda *a, **k: True)
    yield TestClient(app), db, fake, sent
    app.dependency_overrides.clear(); db.close(); engine.dispose()


def auth(email):
    return {'Authorization': 'Bearer ' + create_access_token({'sub': email}), **CHROME}


def signed(body: dict, ts=None, secret=SECRET):
    raw = json.dumps(body).encode()
    ts = str(int(ts or time.time()))
    sig = 'v0=' + hmac.new(secret.encode(), b'v0:' + ts.encode() + b':' + raw, hashlib.sha256).hexdigest()
    return raw, {'x-slack-request-timestamp': ts, 'x-slack-signature': sig, 'content-type': 'application/json'}


def uid(db, email):
    return db.query(User).filter(User.email == email).first().id


def membership(db, email):
    db.expire_all()
    return db.query(SlackMembership).filter(SlackMembership.user_id == uid(db, email)).first()


def setup(client):
    assert client.put('/api/v1/rbac/slack/invite-link', json={'invite_link': LINK}, headers=auth(OWNER)).status_code == 200
    r = client.put('/api/v1/rbac/slack/channels/quality', json={'channel_id': 'C_QA'}, headers=auth(OWNER))
    assert r.status_code == 200, r.text


def invite_and_accept(client, db, sent, role='qa_analyst'):
    r = client.put(f'/api/v1/rbac/users/{uid(db, NEW)}/role', json={'role': role}, headers=auth(OWNER))
    assert r.status_code == 200, r.text
    token = sent[-1][0][4]
    r = client.post('/api/v1/staff-invites/accept', json={'token': token, 'confidentiality': True}, headers=auth(NEW))
    assert r.status_code == 200, r.text


def test_settings_and_access(ctx):
    client, _, _, _ = ctx
    r = client.put('/api/v1/rbac/slack/invite-link', json={'invite_link': 'https://evil.example.com/x'}, headers=auth(OWNER))
    assert r.status_code == 422 and 'join.slack.com' in r.json()['detail']
    setup(client)
    data = client.get('/api/v1/rbac/slack', headers=auth(OWNER)).json()
    assert data['configured'] and data['events_ready'] and data['invite_link'] == LINK
    assert next(d for d in data['departments'] if d['key'] == 'quality')['channel_name'] == 'qa'
    assert {c['name'] for c in data['channels']} == {'qa', 'engineering', 'general'}
    r = client.put('/api/v1/rbac/slack/channels/quality', json={'channel_id': 'C_NOPE'}, headers=auth(OWNER))
    assert r.status_code == 422
    assert client.put('/api/v1/rbac/slack/channels/nowhere', json={'channel_id': 'C_QA'}, headers=auth(OWNER)).status_code == 422
    for path in ('/api/v1/rbac/slack',):
        assert client.get(path, headers=auth(QA)).status_code == 403
    assert client.put('/api/v1/rbac/slack/invite-link', json={'invite_link': LINK}, headers=auth(QA)).status_code == 403


def test_invitation_email_carries_the_slack_link(ctx):
    client, db, _, sent = ctx
    setup(client)
    client.put(f'/api/v1/rbac/users/{uid(db, NEW)}/role', json={'role': 'qa_analyst'}, headers=auth(OWNER))
    slack = sent[-1][1]['slack']
    assert slack == {'link': LINK, 'channel': 'qa'}
    _, body = invitation_message('Nia Newhire', 'qa_analyst', 'Olu Owner', 'tok', slack)
    assert LINK in body and '#qa' in body and 'Join Baalebos on Slack' in body
    _, plain = invitation_message('Nia Newhire', 'qa_analyst', 'Olu Owner', 'tok', None)
    assert 'Slack' not in plain                                   # no link set: no Slack section


def test_added_on_accept_when_already_in_slack(ctx):
    client, db, fake, sent = ctx
    setup(client)
    fake.people[NEW] = 'U_NEW'
    invite_and_accept(client, db, sent)
    m = membership(db, NEW)
    assert (m.status, m.channel_id, m.slack_user_id) == ('added', 'C_QA', 'U_NEW')
    assert 'U_NEW' in fake.members['C_QA']
    assert any(c[0] == 'chat.postMessage' and 'AI evaluation & QA analyst' in c[1]['text'] for c in fake.calls)


def test_waits_then_added_when_they_join_slack(ctx):
    client, db, fake, sent = ctx
    setup(client)
    invite_and_accept(client, db, sent)
    assert membership(db, NEW).status == 'waiting'
    raw, headers = signed({'type': 'event_callback', 'event': {'type': 'team_join', 'user': {
        'id': 'U_NEW', 'profile': {'email': 'New.Hire@example.com'}}}})
    assert client.post('/api/v1/integrations/slack/events', content=raw, headers=headers).status_code == 200
    m = membership(db, NEW)
    assert (m.status, m.slack_user_id) == ('added', 'U_NEW') and 'U_NEW' in fake.members['C_QA']
    # Someone who is not staff joining Slack is ignored.
    raw, headers = signed({'type': 'event_callback', 'event': {'type': 'team_join', 'user': {
        'id': 'U_X', 'profile': {'email': 'stranger@example.com'}}}})
    client.post('/api/v1/integrations/slack/events', content=raw, headers=headers)
    assert 'U_X' not in fake.members['C_QA']


def test_events_must_be_signed(ctx):
    client, _, _, _ = ctx
    raw, headers = signed({'type': 'url_verification', 'challenge': 'abc'})
    r = client.post('/api/v1/integrations/slack/events', content=raw, headers=headers)
    assert r.status_code == 200 and r.json() == {'challenge': 'abc'}
    _, bad = signed({'type': 'url_verification', 'challenge': 'abc'}, secret='wrong')
    assert client.post('/api/v1/integrations/slack/events', content=raw, headers=bad).status_code == 401
    raw_old, old = signed({'type': 'url_verification', 'challenge': 'abc'}, ts=time.time() - 3600)
    assert client.post('/api/v1/integrations/slack/events', content=raw_old, headers=old).status_code == 401
    assert client.post('/api/v1/integrations/slack/events', content=raw).status_code == 401



def test_rejected_events_log_the_reason_only(ctx, caplog, monkeypatch):
    client, _, _, _ = ctx
    url = '/api/v1/integrations/slack/events'
    raw, good = signed({'type': 'url_verification', 'challenge': 'abc'})
    cases = [
        (signed({'type': 'url_verification', 'challenge': 'abc'}, secret='wrong')[1], 'signature mismatch'),
        (signed({'type': 'url_verification', 'challenge': 'abc'}, ts=time.time() - 3600)[1], 'request too old'),
        ({}, 'signature headers missing'),
    ]
    for headers, reason in cases:
        caplog.clear()
        with caplog.at_level('WARNING', logger='backend.app.routes.slack_staff'):
            assert client.post(url, content=raw, headers=headers).status_code == 401
        assert f'Slack event rejected: {reason}' in caplog.text
    from backend.app.core.config import settings
    secret = settings.SLACK_SIGNING_SECRET
    monkeypatch.setattr(settings, 'SLACK_SIGNING_SECRET', '')
    caplog.clear()
    with caplog.at_level('WARNING', logger='backend.app.routes.slack_staff'):
        assert client.post(url, content=raw, headers=good).status_code == 401
    assert 'Slack event rejected: secret not set' in caplog.text
    assert secret not in caplog.text and good['x-slack-signature'] not in caplog.text


def test_existing_staff_are_checked_on_channel_pick_and_check_all(ctx):
    """Staff who joined before Slack was connected: shown as not checked (not 'waiting'),
    added as soon as their department gets a channel, and 'Check everyone now' covers the rest."""
    client, db, fake, _ = ctx
    fake.people[QA] = 'U_QA'
    fake.people[OWNER] = 'U_OWNER'
    rows = {m['name']: m for m in client.get('/api/v1/rbac/slack', headers=auth(OWNER)).json()['members']}
    assert rows['Quinn Analyst']['status'] == 'unchecked' and rows['Quinn Analyst']['status_label'] == 'Not checked yet'
    r = client.put('/api/v1/rbac/slack/channels/quality', json={'channel_id': 'C_QA'}, headers=auth(OWNER))
    assert r.status_code == 200, r.text
    assert 'U_QA' in fake.members['C_QA'] and membership(db, QA).status == 'added'
    assert membership(db, OWNER) is None or membership(db, OWNER).status != 'added'   # other departments untouched
    r = client.post('/api/v1/rbac/slack/check-all', headers=auth(QA))
    assert r.status_code == 403                                   # owner-level permission only
    r = client.post('/api/v1/rbac/slack/check-all', headers=auth(OWNER))
    assert r.status_code == 200, r.text
    rows = {m['name']: m for m in r.json()['members']}
    assert rows['Olu Owner']['status'] == 'no_channel'            # checked; leadership has no channel yet
    assert rows['Quinn Analyst']['status'] == 'added'
    assert not any(m['status'] == 'unchecked' for m in rows.values())

def test_department_move_private_channel_and_removal(ctx):
    client, db, fake, sent = ctx
    setup(client)
    fake.people[NEW] = 'U_NEW'
    invite_and_accept(client, db, sent)
    client.put('/api/v1/rbac/slack/channels/engineering', json={'channel_id': 'C_ENG'}, headers=auth(OWNER))
    # The bot can see the private channel only once invited; pretend it was listed earlier.
    fake.bot_in.add('C_ENG'); client.put('/api/v1/rbac/slack/channels/engineering', json={'channel_id': 'C_ENG'},
                                         headers=auth(OWNER)); fake.bot_in.discard('C_ENG')
    r = client.put(f'/api/v1/rbac/users/{uid(db, NEW)}/department', json={'department': 'engineering'}, headers=auth(OWNER))
    assert r.status_code == 200, r.text
    m = membership(db, NEW)
    assert 'U_NEW' not in fake.members['C_QA']                    # left the old department's channel
    assert m.status == 'error' and m.detail == 'not_in_channel'
    row = next(x for x in client.get('/api/v1/rbac/slack', headers=auth(OWNER)).json()['members'] if x['user_id'] == m.user_id)
    assert '/invite @Baalebos Bot' in row['problem']
    fake.bot_in.add('C_ENG')                                     # the owner invited the bot
    assert client.post(f'/api/v1/rbac/slack/members/{m.user_id}/sync', headers=auth(OWNER)).status_code == 200
    assert membership(db, NEW).status == 'added' and 'U_NEW' in fake.members['C_ENG']
    # Removing the staff role takes them out of the channel.
    assert client.put(f'/api/v1/rbac/users/{m.user_id}/role', json={'role': None}, headers=auth(OWNER)).status_code == 200
    assert membership(db, NEW).status == 'removed' and 'U_NEW' not in fake.members['C_ENG']


def test_nothing_sent_without_a_token(ctx, monkeypatch):
    client, db, fake, sent = ctx
    monkeypatch.setattr(settings, 'SLACK_BOT_TOKEN', '')
    client.put('/api/v1/rbac/slack/invite-link', json={'invite_link': LINK}, headers=auth(OWNER))
    assert client.put('/api/v1/rbac/slack/channels/quality', json={'channel_id': 'C_QA'},
                      headers=auth(OWNER)).status_code == 409
    invite_and_accept(client, db, sent)
    assert sent[-1][1]['slack'] == {'link': LINK, 'channel': None}     # the link still goes in the email
    assert fake.calls == [] and membership(db, NEW) is None
    assert client.get('/api/v1/rbac/slack', headers=auth(OWNER)).json()['configured'] is False
