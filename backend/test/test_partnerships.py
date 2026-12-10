"""Marketing M4: the partner pipeline, follow-ups, the Legal handoff when a deal is
agreed, activation only after Legal closes the matter and the Head of Marketing
confirms, tracked links and joint campaigns, access rules (contact details are
personal data) and erasure."""
import secrets
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.database import Base, get_db
from backend.app.main import app
from backend.app.models.growth import GrowthCounter
from backend.app.models.legal_matter import LegalMatter, LegalMatterEvent
from backend.app.models.partner import Partner, PartnerEvent
from backend.app.models.registry import import_all_models
from backend.app.models.user import User
from backend.app.services import security_events
from backend.app.services.auth_service import create_access_token

HEAD, PARTNERS, MGR, SMM, ANALYST, PM, GC = ('head@example.com', 'partners@example.com', 'mgr@example.com',
                                             'smm@example.com', 'analyst@example.com', 'pm@example.com',
                                             'gc@example.com')
BASE = '/api/v1/console/partners'
TODAY = datetime.utcnow().date()
CHROME = {'user-agent': 'Mozilla/5.0 (Macintosh) AppleWebKit/605.1.15 Safari/605.1.15'}
CONTACT = {'contact_name': 'Tunde Bello', 'contact_email': 'Tunde.Bello@Example.org', 'contact_phone': '+234 801 234 5678'}


@pytest.fixture
def ctx(monkeypatch):
    import_all_models()
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    staff = dict(hashed_password=secrets.token_urlsafe(), is_verified=True, totp_enabled_at=datetime.utcnow())
    db.add_all([User(email=HEAD, full_name='Hana Head', role='head_of_marketing', **staff),
                User(email=PARTNERS, full_name='Pat Partners', role='partnerships_manager', **staff),
                User(email=MGR, full_name='Max Manager', role='marketing_manager', **staff),
                User(email=SMM, full_name='Sade Social', role='social_media_manager', **staff),
                User(email=ANALYST, full_name='Ada Analyst', role='growth_analyst', **staff),
                User(email=PM, full_name='Pam Product', role='product_manager', **staff),
                User(email=GC, full_name='Gail Counsel', role='general_counsel', **staff)])
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    monkeypatch.setattr(security_events, '_session', Session)
    monkeypatch.setattr('backend.app.database.SessionLocal', Session)
    monkeypatch.setattr('backend.app.core.rate_limit.hit', lambda *a, **k: (True, 0))
    audit = []
    monkeypatch.setattr('backend.app.routes.partnerships.record_event',
                        lambda action, actor=None, details=None, trace_id=None: audit.append((action, details)))
    yield TestClient(app), db, audit
    app.dependency_overrides.clear(); db.close(); engine.dispose()


def auth(email):
    return {'Authorization': 'Bearer ' + create_access_token({'sub': email})}


def add_partner(client, name='NACOS Unilag', **extra):
    body = {'name': name, 'kind': 'student_org', 'summary': 'Career week stand and a shared CV clinic.', **CONTACT,
            **extra}
    r = client.post(BASE, json=body, headers=auth(PARTNERS))
    assert r.status_code == 201, r.text
    return next(p for p in r.json()['partners'] if p['name'] == name)


def move(client, partner_id, stage, who=PARTNERS, note=None):
    return client.post(f'{BASE}/{partner_id}/stage', json={'stage': stage, 'note': note}, headers=auth(who))


def live_partner(client, db, **extra):
    p = add_partner(client, **extra)
    for stage in ('contacted', 'in_talks', 'agreed'):
        assert move(client, p['id'], stage).status_code == 200
    matter = db.query(LegalMatter).one()
    assert client.post(f'/api/v1/console/matters/{matter.id}/close', json={'text': 'Agreement signed as reviewed.'},
                       headers=auth(GC)).status_code == 200
    r = move(client, p['id'], 'active', who=HEAD)
    assert r.status_code == 200, r.text
    return next(x for x in r.json()['partners'] if x['id'] == p['id'])


def test_access_and_contact_details(ctx):
    client, _, audit = ctx
    for who in (PARTNERS, HEAD, MGR, ANALYST):
        assert client.get(BASE, headers=auth(who)).status_code == 200
    for who in (SMM, PM, GC):
        assert client.get(BASE, headers=auth(who)).status_code == 403
    p = add_partner(client)
    assert p['contact'] == {'name': 'Tunde Bello', 'email': 'tunde.bello@example.org', 'phone': '+234 801 234 5678'}
    assert p['history'][0]['action'] == 'added'
    for who in (MGR, ANALYST):
        data = client.get(BASE, headers=auth(who)).json()
        assert data['can_manage'] is False and data['owners'] == []
        seen = data['partners'][0]
        assert 'contact' not in seen and 'history' not in seen and 'tunde' not in str(data).lower()
        assert client.post(BASE, json={'name': 'X', 'kind': 'other'}, headers=auth(who)).status_code == 403
        assert move(client, p['id'], 'contacted', who=who).status_code == 403
    # Audit entries hold ids, stages and field names only.
    client.patch(f"{BASE}/{p['id']}", json={'contact_phone': '+234 802 000 0000'}, headers=auth(PARTNERS))
    client.post(f"{BASE}/{p['id']}/notes", json={'note': 'Tunde prefers WhatsApp.'}, headers=auth(PARTNERS))
    assert [a for a, _ in audit] == ['partners.added', 'partners.updated', 'partners.note_added']
    assert audit[1][1]['fields'] == ['contact_phone']
    assert 'tunde' not in str(audit).lower()


def test_validation_owner_and_follow_ups(ctx):
    client, db, _ = ctx
    assert client.post(BASE, json={'name': ' ', 'kind': 'student_org'}, headers=auth(PARTNERS)).status_code == 422
    assert client.post(BASE, json={'name': 'X', 'kind': 'sponsor'}, headers=auth(PARTNERS)).status_code == 422
    assert client.post(BASE, json={'name': 'X', 'kind': 'other', 'contact_email': 'not-an-email'},
                       headers=auth(PARTNERS)).status_code == 422
    analyst = db.query(User).filter_by(email=ANALYST).one()
    assert client.post(BASE, json={'name': 'X', 'kind': 'other', 'owner_id': analyst.id},
                       headers=auth(PARTNERS)).status_code == 422
    assert db.query(Partner).count() == 0
    late = add_partner(client, 'Women in Tech Accra', next_follow_up=(TODAY - timedelta(days=2)).isoformat())
    soon = add_partner(client, 'Campus radio', next_follow_up=(TODAY + timedelta(days=3)).isoformat())
    data = client.get(BASE, headers=auth(PARTNERS)).json()
    assert {o['name'] for o in data['owners']} == {'Hana Head', 'Pat Partners'}
    by_id = {p['id']: p for p in data['partners']}
    assert by_id[late['id']]['overdue_days'] == 2 and by_id[soon['id']]['overdue_days'] == 0
    assert data['totals']['overdue'] == 1 and data['totals']['in_pipeline'] == 2
    head = db.query(User).filter_by(email=HEAD).one()
    r = client.patch(f"{BASE}/{late['id']}", json={'next_follow_up': None, 'owner_id': head.id}, headers=auth(PARTNERS))
    assert r.status_code == 200
    updated = next(p for p in r.json()['partners'] if p['id'] == late['id'])
    assert updated['overdue_days'] == 0 and updated['owner'] == 'Hana Head'
    # Choosing "Me" (no owner) hands the partner back to the person saving.
    r = client.patch(f"{BASE}/{late['id']}", json={'owner_id': None}, headers=auth(PARTNERS))
    assert r.status_code == 200
    assert next(p for p in r.json()['partners'] if p['id'] == late['id'])['owner'] == 'Pat Partners'


def test_agreed_opens_a_legal_matter_and_only_legal_review_plus_head_make_it_active(ctx):
    client, db, audit = ctx
    p = add_partner(client)
    assert move(client, p['id'], 'active', who=HEAD).status_code == 409          # not from prospect
    for stage in ('contacted', 'in_talks'):
        assert move(client, p['id'], stage).status_code == 200
    assert db.query(LegalMatter).count() == 0
    r = move(client, p['id'], 'agreed')
    assert r.status_code == 200
    matter = db.query(LegalMatter).one()
    assert matter.kind == 'partner_agreement' and matter.status == 'open'
    assert matter.title == 'Partner agreement: NACOS Unilag' and matter.counterparty == 'NACOS Unilag'
    opened_note = db.query(LegalMatterEvent).filter_by(matter_id=matter.id, action='opened').one().note
    assert 'Pat Partners' in opened_note and 'tunde' not in opened_note.lower()   # no contact details sent to Legal
    seen = next(x for x in r.json()['partners'] if x['id'] == p['id'])
    assert seen['legal'] == {'ref': f'LM-{matter.id:04d}', 'status': 'open', 'status_label': 'Open', 'closed_on': None}
    assert audit[-1] == ('partners.stage', {'partner_id': p['id'], 'stage_from': 'in_talks', 'stage_to': 'agreed',
                                            'legal_matter_id': matter.id})
    # Legal sees it in its own queue.
    assert any(m['ref'] == f'LM-{matter.id:04d}' for m in
               client.get('/api/v1/console/matters', headers=auth(GC)).json()['items'])
    # The partnerships manager cannot make it active; the Head of Marketing must wait for Legal.
    assert move(client, p['id'], 'active').status_code == 403
    r = move(client, p['id'], 'active', who=HEAD)
    assert r.status_code == 409 and f'LM-{matter.id:04d}' in r.json()['detail']
    # Back to talks and agreed again while Legal is still on it: the same matter is reused.
    move(client, p['id'], 'in_talks', note='Changing the dates')
    move(client, p['id'], 'agreed')
    assert db.query(LegalMatter).count() == 1
    client.post(f'/api/v1/console/matters/{matter.id}/close', json={'text': 'Reviewed and signed.'}, headers=auth(GC))
    r = move(client, p['id'], 'active', who=HEAD)
    assert r.status_code == 200, r.text
    live = next(x for x in r.json()['partners'] if x['id'] == p['id'])
    assert live['stage'] == 'active' and live['activated_by'] == 'Hana Head'
    assert live['link'].endswith(f"/api/v1/go/{live['code']}") and live['legal']['status'] == 'closed'
    # Active partnerships can only end, with a reason; ended is final.
    assert move(client, p['id'], 'in_talks').status_code == 409
    assert move(client, p['id'], 'agreed').status_code == 409
    assert move(client, p['id'], 'ended').status_code == 422
    assert move(client, p['id'], 'ended', note='Term finished').status_code == 200
    assert move(client, p['id'], 'prospect').status_code == 409
    assert client.patch(f"{BASE}/{p['id']}", json={'name': 'New'}, headers=auth(PARTNERS)).status_code == 409
    history = [e.note for e in db.query(PartnerEvent).filter_by(partner_id=p['id']).order_by(PartnerEvent.id)]
    assert 'Agreed → Active' in history and 'Active → Ended: Term finished' in history


def test_agreeing_again_after_legal_closed_opens_a_new_matter(ctx):
    client, db, _ = ctx
    p = add_partner(client)
    move(client, p['id'], 'agreed')
    first = db.query(LegalMatter).one()
    client.post(f'/api/v1/console/matters/{first.id}/close', json={'text': 'Not signed.'}, headers=auth(GC))
    move(client, p['id'], 'in_talks', note='New terms')
    move(client, p['id'], 'agreed')
    assert db.query(LegalMatter).count() == 2
    assert db.get(Partner, p['id']).legal_matter_id != first.id


def test_tracked_link_and_joint_campaign(ctx):
    client, db, _ = ctx
    campaign = client.post('/api/v1/console/marketing/campaigns',
                           json={'name': 'Career week', 'channels': ['linkedin'], 'starts_on': TODAY.isoformat()},
                           headers=auth(HEAD))
    assert campaign.status_code == 201, campaign.text
    campaign_id = campaign.json()['id']
    client.post(f'/api/v1/console/marketing/campaigns/{campaign_id}/approve', headers=auth(HEAD))
    p = add_partner(client, campaign_id=campaign_id)
    # Not active yet: the link goes home and counts nothing.
    r = client.get(f"/api/v1/go/{p['code']}", headers=CHROME, follow_redirects=False)
    assert r.status_code == 302 and 'utm_campaign' not in r.headers['location']
    assert db.query(GrowthCounter).count() == 0
    live = live_partner(client, db, name='Dev community meetup', campaign_id=campaign_id)
    r = client.get(f"/api/v1/go/{live['code']}", headers=CHROME, follow_redirects=False)
    assert r.headers['location'].endswith(f"/?utm_source=partner&utm_medium=partner&utm_campaign={live['code']}")
    client.get(f"/api/v1/go/{live['code']}", headers={'user-agent': 'WhatsApp/2.23'}, follow_redirects=False)
    db.add_all([User(email=f'p{i}@example.org', hashed_password='x', is_verified=i == 0, signup_utm_campaign=live['code'])
                for i in range(2)] +
               [User(email='c0@example.org', hashed_password='x', is_verified=True, signup_utm_campaign='career-week')])
    db.commit()
    data = client.get(BASE, headers=auth(ANALYST)).json()
    seen = next(x for x in data['partners'] if x['id'] == live['id'])
    assert seen['results'] == {'clicks': 1, 'signups': 2, 'verified': 1, 'paid': 0}
    assert seen['campaign']['name'] == 'Career week' and seen['campaign']['results']['signups'] == 1
    assert data['totals']['active'] == 1 and data['totals']['signups'] == 2
    # Codes are shared with campaigns, so a campaign cannot take a partner's code.
    clash = client.post('/api/v1/console/marketing/campaigns', json={'name': 'X', 'code': live['code']}, headers=auth(HEAD))
    assert clash.status_code == 409
    # The campaign names its partners for people who can see partnerships, and not for others.
    by_head = next(c for c in client.get('/api/v1/console/marketing', headers=auth(HEAD)).json()['campaigns']
                   if c['id'] == campaign_id)
    assert by_head['partners'] == ['Dev community meetup', 'NACOS Unilag']
    by_smm = next(c for c in client.get('/api/v1/console/marketing', headers=auth(SMM)).json()['campaigns']
                  if c['id'] == campaign_id)
    assert 'partners' not in by_smm
    # An unknown campaign cannot be linked.
    assert client.post(BASE, json={'name': 'Y', 'kind': 'other', 'campaign_id': 9999},
                       headers=auth(PARTNERS)).status_code == 404


def test_erasure(ctx):
    client, db, _ = ctx
    p = add_partner(client)
    move(client, p['id'], 'contacted')
    from backend.app.services.privacy import erase_user, export_user_data
    contact = User(email='tunde.bello@example.org', hashed_password='x', is_verified=True)
    db.add(contact)
    db.commit()
    assert export_user_data(db, contact)['partner_contact'] == [
        {'partner': 'NACOS Unilag', 'contact_name': 'Tunde Bello', 'contact_email': 'tunde.bello@example.org',
         'contact_phone': '+234 801 234 5678'}]
    erase_user(db, contact, requested_by='test')
    erase_user(db, db.query(User).filter_by(email=PARTNERS).one(), requested_by='test')
    db.expire_all()
    partner = db.get(Partner, p['id'])
    assert partner.contact_name is None and partner.contact_email is None and partner.contact_phone is None
    assert partner.owner_id is None and partner.created_by is None and partner.stage == 'contacted'
    assert all(e.user_id is None for e in db.query(PartnerEvent).all())
