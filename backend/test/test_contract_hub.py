"""Contract & hourly work hub. Hidden from members until an admin switches it on;
members only ever see platforms that are live and verified; changing member-facing
wording sends a platform back to draft for re-checking; only admins manage it; and
click counts store nothing about the visitor."""
import secrets
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.database import Base, get_db
from backend.app.main import app
from backend.app.models.contract_hub import ContractPlatform
from backend.app.models.growth import GrowthCounter
from backend.app.models.registry import import_all_models
from backend.app.models.user import User
from backend.app.services import security_events
from backend.app.services.auth_service import create_access_token

ADMIN, MARKETER, SEEKER = 'owner@example.com', 'hom@example.com', 'seeker@example.com'
CONSOLE, MEMBER, TRACK = '/api/v1/console/contract-hub', '/api/v1/contract-work', '/api/v1/track/contract-click'


@pytest.fixture
def ctx(monkeypatch):
    import_all_models()
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    staff = dict(hashed_password=secrets.token_urlsafe(), is_verified=True, totp_enabled_at=datetime.utcnow())
    db.add_all([User(email=ADMIN, full_name='Olu Owner', role='super_admin', **staff),
                User(email=MARKETER, full_name='Hana Marketing', role='head_of_marketing', **staff),
                User(email=SEEKER, full_name='Sola Seeker', hashed_password='x', is_verified=True)])
    # What the migration adds: the two cards already live on the Jobs page.
    db.add_all([ContractPlatform(slug='micro1', name='micro1', label='Partner opportunity',
                                 headline='AI training & expert roles at micro1', description='Remote AI projects.',
                                 facts=['Remote, worldwide', 'Paid hourly'], pay_type='hourly',
                                 url='https://refer.micro1.ai/x', is_referral=True, status='live', verified=True,
                                 verification_note='Carried over', sort_order=10),
                ContractPlatform(slug='mercor', name='Mercor', label='Referral opportunity',
                                 headline='Remote contract & expert projects on Mercor', description='Projects.',
                                 facts=['Remote'], pay_type='hourly', url='https://t.mercor.com/x', is_referral=True,
                                 disclaimer='Not affiliated with Mercor.', status='live', verified=True,
                                 verification_note='Carried over', sort_order=20)])
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    monkeypatch.setattr(security_events, '_session', Session)
    monkeypatch.setattr('backend.app.database.SessionLocal', Session)
    monkeypatch.setattr('backend.app.core.rate_limit.hit', lambda *a, **k: (True, 0))
    audit = []
    monkeypatch.setattr('backend.app.routes.contract_hub.record_event',
                        lambda action, actor=None, details=None, trace_id=None: audit.append((action, details)))
    yield TestClient(app), db, audit
    app.dependency_overrides.clear(); db.close(); engine.dispose()


def auth(email):
    return {'Authorization': 'Bearer ' + create_access_token({'sub': email})}


DRAFT = {'slug': 'new-platform', 'name': 'New Platform', 'headline': 'Remote projects',
         'description': 'Unchecked draft wording.', 'facts': ['Remote'], 'pay_type': 'hourly',
         'url': 'https://example.com/jobs'}


def test_hub_is_hidden_from_members_until_switched_on(ctx):
    client, _, _ = ctx
    assert client.get(MEMBER, headers=auth(SEEKER)).status_code == 404
    assert client.post(TRACK, json={'platform': 'micro1'}).status_code == 404
    assert client.get(MEMBER).status_code == 401

    preview = client.get(MEMBER, headers=auth(ADMIN)).json()       # admins can preview while it is off
    assert preview['enabled'] is False and preview['preview'] is True
    assert [p['slug'] for p in preview['platforms']] == ['micro1', 'mercor']

    assert client.put(f'{CONSOLE}/visibility', json={'enabled': True}, headers=auth(ADMIN)).json()['enabled'] is True
    shown = client.get(MEMBER, headers=auth(SEEKER)).json()
    assert shown['enabled'] is True and shown['preview'] is False
    assert shown['platforms'][1]['disclaimer'] == 'Not affiliated with Mercor.'
    assert 'verification_note' not in shown['platforms'][0] and 'id' not in shown['platforms'][0]

    client.put(f'{CONSOLE}/visibility', json={'enabled': False}, headers=auth(ADMIN))
    assert client.get(MEMBER, headers=auth(SEEKER)).status_code == 404


def test_only_admins_manage_the_hub(ctx):
    client, _, _ = ctx
    for who in (MARKETER, SEEKER):
        assert client.get(CONSOLE, headers=auth(who)).status_code == 403
        assert client.put(f'{CONSOLE}/visibility', json={'enabled': True}, headers=auth(who)).status_code == 403
        assert client.post(f'{CONSOLE}/platforms', json=DRAFT, headers=auth(who)).status_code == 403
        assert client.get(MEMBER, headers=auth(who)).status_code == 404     # no preview without admin:access
    assert client.get(CONSOLE).status_code == 401


def test_unverified_drafts_never_reach_members(ctx):
    client, _, audit = ctx
    created = client.post(f'{CONSOLE}/platforms', json=DRAFT, headers=auth(ADMIN))
    assert created.status_code == 201
    draft = created.json()
    assert draft['status'] == 'draft' and draft['verified'] is False and draft['shown_to_members'] is False
    assert draft['label'] == 'Partner opportunity'

    # Can't go live before the facts are verified, and verifying needs a note.
    assert client.put(f'{CONSOLE}/platforms/{draft["id"]}/status', json={'status': 'live'},
                      headers=auth(ADMIN)).status_code == 409
    assert client.put(f'{CONSOLE}/platforms/{draft["id"]}/verification', json={'verified': True, 'note': '  '},
                      headers=auth(ADMIN)).status_code == 422

    client.put(f'{CONSOLE}/visibility', json={'enabled': True}, headers=auth(ADMIN))
    assert 'new-platform' not in [p['slug'] for p in client.get(MEMBER, headers=auth(SEEKER)).json()['platforms']]
    assert client.post(TRACK, json={'platform': 'new-platform'}).status_code == 404

    # Verified but still a draft: still hidden.
    v = client.put(f'{CONSOLE}/platforms/{draft["id"]}/verification',
                   json={'verified': True, 'note': 'Checked against example.com/jobs on 10 Dec'}, headers=auth(ADMIN))
    assert v.json()['verified'] is True and v.json()['verified_at']
    assert 'new-platform' not in [p['slug'] for p in client.get(MEMBER, headers=auth(SEEKER)).json()['platforms']]

    live = client.put(f'{CONSOLE}/platforms/{draft["id"]}/status', json={'status': 'live'}, headers=auth(ADMIN))
    assert live.json()['shown_to_members'] is True
    assert 'new-platform' in [p['slug'] for p in client.get(MEMBER, headers=auth(SEEKER)).json()['platforms']]
    assert ('contract_hub.platform_verified', {'slug': 'new-platform'}) in audit


def test_changing_wording_sends_a_platform_back_for_checking(ctx):
    client, db, audit = ctx
    pid = db.query(ContractPlatform).filter_by(slug='mercor').one().id
    client.put(f'{CONSOLE}/visibility', json={'enabled': True}, headers=auth(ADMIN))

    same = client.patch(f'{CONSOLE}/platforms/{pid}', json={'sort_order': 5}, headers=auth(ADMIN)).json()
    assert same['verified'] is True and same['status'] == 'live'          # order isn't member-facing wording

    edited = client.patch(f'{CONSOLE}/platforms/{pid}', json={'headline': 'Different claim'}, headers=auth(ADMIN)).json()
    assert edited['verified'] is False and edited['status'] == 'draft' and edited['verification_note'] is None
    assert [p['slug'] for p in client.get(MEMBER, headers=auth(SEEKER)).json()['platforms']] == ['micro1']
    assert audit[-1] == ('contract_hub.platform_updated', {'slug': 'mercor', 'fields': ['headline'], 'unverified': True})

    # The short name never changes (click counts are kept under it).
    client.patch(f'{CONSOLE}/platforms/{pid}', json={'slug': 'renamed'}, headers=auth(ADMIN))
    assert db.get(ContractPlatform, pid).slug == 'mercor'


def test_hub_cannot_be_shown_with_nothing_to_show(ctx):
    client, db, _ = ctx
    for p in db.query(ContractPlatform):
        client.put(f'{CONSOLE}/platforms/{p.id}/verification', json={'verified': False}, headers=auth(ADMIN))
    r = client.put(f'{CONSOLE}/visibility', json={'enabled': True}, headers=auth(ADMIN))
    assert r.status_code == 409 and 'verified platform live' in r.json()['detail']
    assert client.get(MEMBER, headers=auth(SEEKER)).status_code == 404


def test_validation_and_deletion(ctx):
    client, db, _ = ctx
    bad = [{**DRAFT, 'url': 'http://example.com'}, {**DRAFT, 'url': 'javascript:alert(1)'},
           {**DRAFT, 'slug': 'Bad Slug'}, {**DRAFT, 'pay_type': 'salary'}, {**DRAFT, 'facts': ['a'] * 5},
           {**DRAFT, 'name': ''}]
    for body in bad:
        assert client.post(f'{CONSOLE}/platforms', json=body, headers=auth(ADMIN)).status_code == 422, body
    assert client.post(f'{CONSOLE}/platforms', json={**DRAFT, 'slug': 'micro1'}, headers=auth(ADMIN)).status_code == 409

    live_id = db.query(ContractPlatform).filter_by(slug='micro1').one().id
    assert client.delete(f'{CONSOLE}/platforms/{live_id}', headers=auth(ADMIN)).status_code == 409
    draft_id = client.post(f'{CONSOLE}/platforms', json=DRAFT, headers=auth(ADMIN)).json()['id']
    assert client.delete(f'{CONSOLE}/platforms/{draft_id}', headers=auth(ADMIN)).status_code == 204
    assert db.get(ContractPlatform, draft_id) is None


def test_clicks_are_counted_without_visitor_data(ctx):
    client, db, _ = ctx
    client.put(f'{CONSOLE}/visibility', json={'enabled': True}, headers=auth(ADMIN))
    for _ in range(3):
        assert client.post(TRACK, json={'platform': 'mercor'}).status_code == 204
    assert client.post(TRACK, json={'platform': 'nope'}).status_code == 404
    rows = db.query(GrowthCounter).filter(GrowthCounter.kind.like('contract_click:%')).all()
    assert [(r.kind, r.count) for r in rows] == [('contract_click:mercor', 3)]
    overview = client.get(CONSOLE, headers=auth(ADMIN)).json()
    assert {p['slug']: p['clicks_30d'] for p in overview['platforms']} == {'micro1': 0, 'mercor': 3}
    assert overview['enabled'] is True and overview['shown_to_members'] == 2
