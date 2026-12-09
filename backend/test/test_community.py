"""Marketing M2: communities, staff-entered member counts, join and site links,
activities, versioned guidelines, the relationship log (personal data), access
rules, audit entries and erasure of a staff member."""
import secrets
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.database import Base, get_db
from backend.app.main import app
from backend.app.models.community import Community, CommunityActivity, CommunityContact, CommunityGuideline, CommunityMemberCount
from backend.app.models.growth import GrowthCounter
from backend.app.models.registry import import_all_models
from backend.app.models.user import User
from backend.app.services import security_events
from backend.app.services.auth_service import create_access_token

HEAD, COMMUNITY, MGR, SMM, ANALYST, AMB, PM = ('head@example.com', 'cm@example.com', 'mgr@example.com',
                                              'smm@example.com', 'analyst@example.com', 'amb@example.com',
                                              'pm@example.com')
BASE = '/api/v1/console/community'
TODAY = datetime.utcnow().date()
CHROME = {'user-agent': 'Mozilla/5.0 (Macintosh) AppleWebKit/605.1.15 Safari/605.1.15'}
GUIDE = 'Be kind. No spam, no fake job offers, and no sharing of other members\' contact details.'


@pytest.fixture
def ctx(monkeypatch):
    import_all_models()
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    staff = dict(hashed_password=secrets.token_urlsafe(), is_verified=True, totp_enabled_at=datetime.utcnow())
    db.add_all([User(email=HEAD, full_name='Hana Head', role='head_of_marketing', **staff),
                User(email=COMMUNITY, full_name='Cam Community', role='community_manager', **staff),
                User(email=MGR, full_name='Max Manager', role='marketing_manager', **staff),
                User(email=SMM, full_name='Sade Social', role='social_media_manager', **staff),
                User(email=ANALYST, full_name='Ada Analyst', role='growth_analyst', **staff),
                User(email=AMB, full_name='Amb Lead', role='ambassador_lead', **staff),
                User(email=PM, full_name='Pam Product', role='product_manager', **staff)])
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    monkeypatch.setattr(security_events, '_session', Session)
    monkeypatch.setattr('backend.app.database.SessionLocal', Session)
    monkeypatch.setattr('backend.app.core.rate_limit.hit', lambda *a, **k: (True, 0))
    audit = []
    monkeypatch.setattr('backend.app.routes.community.record_event',
                        lambda action, actor=None, details=None, trace_id=None: audit.append((action, details)))
    yield TestClient(app), db, audit
    app.dependency_overrides.clear(); db.close(); engine.dispose()


def auth(email):
    return {'Authorization': 'Bearer ' + create_access_token({'sub': email})}


def add_community(client, **extra):
    body = {'name': 'Baalebos Job Seekers', 'platform': 'whatsapp',
            'join_url': 'https://chat.whatsapp.com/AbCdEf123', **extra}
    r = client.post(f'{BASE}/communities', json=body, headers=auth(COMMUNITY))
    assert r.status_code == 201, r.text
    return next(c for c in r.json()['communities'] if c['name'] == body['name'])


def test_access(ctx):
    client, _, _ = ctx
    for who, code in ((HEAD, 200), (COMMUNITY, 200), (MGR, 200), (SMM, 200), (ANALYST, 200), (AMB, 403), (PM, 403)):
        assert client.get(BASE, headers=auth(who)).status_code == code, who
    body = {'name': 'X', 'platform': 'discord'}
    for who in (MGR, SMM, ANALYST):
        assert client.post(f'{BASE}/communities', json=body, headers=auth(who)).status_code == 403
    # The relationship log holds personal data: community manager and head only.
    for who, code in ((HEAD, 200), (COMMUNITY, 200), (MGR, 403), (SMM, 403), (ANALYST, 403)):
        assert client.get(f'{BASE}/contacts', headers=auth(who)).status_code == code, who
    flags = client.get(BASE, headers=auth(ANALYST)).json()
    assert flags['can_manage'] is False and flags['can_see_contacts'] is False


def test_communities_member_counts_and_links(ctx):
    client, db, audit = ctx
    assert client.post(f'{BASE}/communities', json={'name': 'X', 'platform': 'myspace'}, headers=auth(COMMUNITY)).status_code == 422
    assert client.post(f'{BASE}/communities', json={'name': 'X', 'platform': 'discord', 'join_url': 'http://x.com/a'},
                       headers=auth(COMMUNITY)).status_code == 422
    assert client.post(f'{BASE}/communities', json={'name': 'X', 'platform': 'discord', 'join_url': 'javascript:alert(1)'},
                       headers=auth(COMMUNITY)).status_code == 422
    c = add_community(client)
    assert c['code'] == 'baalebos-job-seekers' and c['members'] is None
    assert c['links']['join'].endswith('/api/v1/go/baalebos-job-seekers?to=join')
    # Member counts are entered by staff, never in the future, and history is kept.
    url = f"{BASE}/communities/{c['id']}/members"
    assert client.post(url, json={'members': 10, 'as_of': (TODAY + timedelta(days=1)).isoformat()}, headers=auth(COMMUNITY)).status_code == 422
    assert client.post(url, json={'members': -1, 'as_of': TODAY.isoformat()}, headers=auth(COMMUNITY)).status_code == 422
    client.post(url, json={'members': 380, 'as_of': (TODAY - timedelta(days=7)).isoformat()}, headers=auth(COMMUNITY))
    data = client.post(url, json={'members': 412, 'as_of': TODAY.isoformat()}, headers=auth(COMMUNITY)).json()
    row = data['communities'][0]
    assert row['members']['count'] == 412 and row['members']['change'] == 32 and row['members']['entered_by'] == 'Cam Community'
    assert data['totals']['members_entered'] == 412
    assert db.query(CommunityMemberCount).count() == 2
    # Join link: counts a join click and goes to the community's own invite link.
    r = client.get('/api/v1/go/baalebos-job-seekers?to=join', headers=CHROME, follow_redirects=False)
    assert r.status_code == 302 and r.headers['location'] == 'https://chat.whatsapp.com/AbCdEf123'
    client.get('/api/v1/go/baalebos-job-seekers?to=join', headers={'user-agent': 'WhatsApp/2.23'}, follow_redirects=False)
    # Site link: counts a click and tags sign-ups with the community code.
    r = client.get('/api/v1/go/baalebos-job-seekers', headers=CHROME, follow_redirects=False)
    assert r.headers['location'].endswith('/?utm_source=whatsapp&utm_medium=community&utm_campaign=baalebos-job-seekers')
    db.add_all([User(email=f's{i}@example.com', hashed_password='x', is_verified=i == 0,
                     signup_utm_campaign='baalebos-job-seekers') for i in range(2)])
    db.commit()
    row = client.get(BASE, headers=auth(ANALYST)).json()['communities'][0]
    assert row['join_clicks'] == 1 and row['results']['clicks'] == 1
    assert row['results']['signups'] == 2 and row['results']['verified'] == 1
    # Archived communities stop counting.
    client.patch(f"{BASE}/communities/{c['id']}", json={'status': 'archived'}, headers=auth(COMMUNITY))
    r = client.get('/api/v1/go/baalebos-job-seekers?to=join', headers=CHROME, follow_redirects=False)
    assert 'whatsapp' not in r.headers['location']
    assert db.query(GrowthCounter).filter_by(kind='community_join:baalebos-job-seekers').one().count == 1
    assert {'community.community_added', 'community.members_recorded', 'community.community_updated'} <= {a for a, _ in audit}


def test_codes_are_unique_across_campaigns_and_communities(ctx):
    client, db, _ = ctx
    r = client.post('/api/v1/console/marketing/campaigns', json={'name': 'Baalebos Job Seekers'}, headers=auth(HEAD))
    assert r.json()['code'] == 'baalebos-job-seekers'
    assert add_community(client)['code'] == 'baalebos-job-seekers-2'
    r = client.post('/api/v1/console/marketing/campaigns', json={'name': 'X', 'code': 'baalebos-job-seekers-2'},
                    headers=auth(HEAD))
    assert r.status_code == 409


def test_activities(ctx):
    client, db, audit = ctx
    c = add_community(client)
    body = {'kind': 'webinar', 'title': 'CV review live', 'host': 'Recruiter guest', 'community_id': c['id'],
            'starts_on': (TODAY + timedelta(days=5)).isoformat()}
    data = client.post(f'{BASE}/activities', json=body, headers=auth(COMMUNITY)).json()
    future = data['activities'][0]
    assert future['community'] == 'Baalebos Job Seekers' and future['link'].endswith('/api/v1/go/cv-review-live')
    assert data['totals']['upcoming_activities'] == 1
    # Not done before it starts.
    assert client.post(f"{BASE}/activities/{future['id']}/done", json={'attendance': 10}, headers=auth(COMMUNITY)).status_code == 409
    past = client.post(f'{BASE}/activities', json={**body, 'title': 'Ask a recruiter', 'kind': 'ama',
                                                   'starts_on': (TODAY - timedelta(days=3)).isoformat()},
                       headers=auth(COMMUNITY)).json()['activities']
    past = next(a for a in past if a['title'] == 'Ask a recruiter')
    r = client.get('/api/v1/go/ask-a-recruiter', headers=CHROME, follow_redirects=False)
    assert r.headers['location'].endswith('utm_medium=community_event&utm_campaign=ask-a-recruiter')
    assert client.post(f"{BASE}/activities/{past['id']}/done", json={'attendance': -5}, headers=auth(COMMUNITY)).status_code == 422
    done = client.post(f"{BASE}/activities/{past['id']}/done", json={'attendance': 58}, headers=auth(COMMUNITY)).json()
    assert next(a for a in done['activities'] if a['id'] == past['id'])['attendance'] == 58
    assert done['totals']['attendance_entered'] == 58
    # Closed activities are a record.
    assert client.patch(f"{BASE}/activities/{past['id']}", json={'title': 'X'}, headers=auth(COMMUNITY)).status_code == 409
    cancelled = client.post(f"{BASE}/activities/{future['id']}/cancel", headers=auth(COMMUNITY)).json()
    assert next(a for a in cancelled['activities'] if a['id'] == future['id'])['link'] is None
    assert client.post(f"{BASE}/activities/{future['id']}/cancel", headers=auth(COMMUNITY)).status_code == 409
    assert {'community.activity_added', 'community.activity_done', 'community.activity_cancelled'} <= {a for a, _ in audit}


def test_guidelines_versions(ctx):
    client, db, audit = ctx
    assert client.put(f'{BASE}/guidelines/draft', json={'body': 'short'}, headers=auth(COMMUNITY)).status_code == 422
    g = client.put(f'{BASE}/guidelines/draft', json={'body': GUIDE, 'change_note': 'First version'},
                   headers=auth(COMMUNITY)).json()['guidelines']
    assert g['draft']['version'] == 1 and g['in_force'] is None
    # Saving again edits the same draft.
    g = client.put(f'{BASE}/guidelines/draft', json={'body': GUIDE + ' Report scams.'}, headers=auth(COMMUNITY)).json()['guidelines']
    assert g['draft']['version'] == 1 and db.query(CommunityGuideline).count() == 1
    # Only an approver (Head of Marketing) approves.
    assert client.post(f'{BASE}/guidelines/approve', headers=auth(COMMUNITY)).status_code == 403
    g = client.post(f'{BASE}/guidelines/approve', headers=auth(HEAD)).json()['guidelines']
    assert g['in_force']['version'] == 1 and g['in_force']['approved_by'] == 'Hana Head' and g['draft'] is None
    client.put(f'{BASE}/guidelines/draft', json={'body': GUIDE + ' v2'}, headers=auth(COMMUNITY))
    g = client.post(f'{BASE}/guidelines/approve', headers=auth(HEAD)).json()['guidelines']
    assert g['in_force']['version'] == 2
    assert [(h['version'], h['status']) for h in g['history']] == [(2, 'in_force'), (1, 'superseded')]
    assert 'body' not in g['history'][0]
    client.put(f'{BASE}/guidelines/draft', json={'body': GUIDE + ' v3'}, headers=auth(COMMUNITY))
    # An unapproved draft is not part of the version history.
    assert [h['version'] for h in client.get(BASE, headers=auth(HEAD)).json()['guidelines']['history']] == [2, 1]
    assert client.delete(f'{BASE}/guidelines/draft', headers=auth(COMMUNITY)).json()['guidelines']['draft'] is None
    assert client.delete(f'{BASE}/guidelines/draft', headers=auth(COMMUNITY)).status_code == 409
    assert client.post(f'{BASE}/guidelines/approve', headers=auth(HEAD)).status_code == 409
    assert {'community.guidelines_draft_saved', 'community.guidelines_approved',
            'community.guidelines_draft_discarded'} <= {a for a, _ in audit}


def test_relationship_log_is_private_and_audited_without_names(ctx):
    client, db, audit = ctx
    c = add_community(client)
    r = client.post(f'{BASE}/contacts', json={'name': 'Tolu Moderator', 'relation': 'moderator', 'community_id': c['id'],
                                             'notes': 'Runs the Lagos chapter.'}, headers=auth(COMMUNITY))
    assert r.status_code == 201
    contact = r.json()['contacts'][0]
    assert contact['community'] == 'Baalebos Job Seekers'
    assert client.post(f'{BASE}/contacts', json={'name': 'X', 'relation': 'boss'}, headers=auth(COMMUNITY)).status_code == 422
    edited = client.patch(f"{BASE}/contacts/{contact['id']}", json={'last_contacted_on': TODAY.isoformat()},
                          headers=auth(COMMUNITY)).json()['contacts'][0]
    assert edited['last_contacted_on'] == TODAY.isoformat() and edited['notes'] == 'Runs the Lagos chapter.'
    # Names never reach the overview (readable by analysts) or the audit log.
    assert 'Tolu' not in client.get(BASE, headers=auth(ANALYST)).text
    assert all('Tolu' not in str(d) and 'Lagos' not in str(d) for _, d in audit)
    assert client.delete(f"{BASE}/contacts/{contact['id']}", headers=auth(COMMUNITY)).json()['contacts'] == []
    assert db.query(CommunityContact).count() == 0


def test_erasing_staff_keeps_community_records(ctx):
    client, db, _ = ctx
    c = add_community(client)
    client.post(f"{BASE}/communities/{c['id']}/members", json={'members': 5, 'as_of': TODAY.isoformat()}, headers=auth(COMMUNITY))
    client.put(f'{BASE}/guidelines/draft', json={'body': GUIDE}, headers=auth(COMMUNITY))
    client.post(f'{BASE}/guidelines/approve', headers=auth(HEAD))
    from backend.app.services.privacy import erase_user
    for email in (COMMUNITY, HEAD):
        erase_user(db, db.query(User).filter_by(email=email).one(), requested_by='test')
    db.expire_all()
    community = db.get(Community, c['id'])
    assert community.owner_id is None and community.created_by is None
    assert db.query(CommunityMemberCount).one().entered_by is None
    g = db.query(CommunityGuideline).one()
    assert g.edited_by is None and g.approved_by is None and g.status == 'in_force'


def test_old_activities_stay_listed_while_their_link_counts(ctx):
    """Codex finding on #113: an activity older than 120 days vanished from the overview while its link
    still counted clicks and sign-ups, and an old planned one could no longer be closed."""
    client, db, _ = ctx
    old = (TODAY - timedelta(days=200)).isoformat()
    for title in ('Old planned webinar', 'Old done meetup', 'Old cancelled AMA'):
        client.post(f'{BASE}/activities', json={'kind': 'webinar', 'title': title, 'starts_on': old}, headers=auth(COMMUNITY))
    ids = {a.title: a.id for a in db.query(CommunityActivity)}
    client.post(f"{BASE}/activities/{ids['Old done meetup']}/done", json={'attendance': 12}, headers=auth(COMMUNITY))
    client.post(f"{BASE}/activities/{ids['Old cancelled AMA']}/cancel", headers=auth(COMMUNITY))
    client.get('/api/v1/go/old-done-meetup', headers=CHROME, follow_redirects=False)
    listed = {a['title']: a for a in client.get(BASE, headers=auth(ANALYST)).json()['activities']}
    assert set(listed) == {'Old planned webinar', 'Old done meetup'}
    assert listed['Old done meetup']['results']['clicks'] == 1
    assert client.post(f"{BASE}/activities/{ids['Old planned webinar']}/cancel", headers=auth(COMMUNITY)).status_code == 200
