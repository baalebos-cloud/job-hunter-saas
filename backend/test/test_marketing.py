"""Marketing M1: who can see and change campaigns, approval rules, results that are
counted (never typed in), the tracked link, the content calendar, the feature
promotion list, the Marketing roles and department, and erasure of a staff member."""
import secrets
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.database import Base, get_db
from backend.app.dependencies.roles import DEFAULT_MATRIX
from backend.app.main import app
from backend.app.models.growth import GrowthCounter
from backend.app.models.marketing import MarketingCampaign, MarketingPost
from backend.app.models.registry import import_all_models
from backend.app.models.subscription import Subscription
from backend.app.models.user import User
from backend.app.services import departments, security_events
from backend.app.services import marketing as svc
from backend.app.services.auth_service import create_access_token

HEAD, MGR, SMM, ANALYST, COMMUNITY, PM, COUNSEL, OWNER = (
    'head@example.com', 'mgr@example.com', 'smm@example.com', 'analyst@example.com', 'community@example.com',
    'pm@example.com', 'counsel@example.com', 'owner@example.com')
BASE = '/api/v1/console/marketing'
TODAY = datetime.utcnow().date()
CHROME = {'user-agent': 'Mozilla/5.0 (Windows NT 10.0) AppleWebKit/537.36 Chrome/120 Safari/537.36'}


@pytest.fixture
def ctx(monkeypatch):
    import_all_models()
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    staff = dict(hashed_password=secrets.token_urlsafe(), is_verified=True, totp_enabled_at=datetime.utcnow())
    db.add_all([User(email=HEAD, full_name='Hana Head', role='head_of_marketing', **staff),
                User(email=MGR, full_name='Max Manager', role='marketing_manager', **staff),
                User(email=SMM, full_name='Sade Social', role='social_media_manager', **staff),
                User(email=ANALYST, full_name='Ada Analyst', role='growth_analyst', **staff),
                User(email=COMMUNITY, full_name='Cam Community', role='community_manager', **staff),
                User(email=PM, full_name='Pam Product', role='product_manager', **staff),
                User(email=COUNSEL, full_name='Lee Counsel', role='legal_counsel', **staff),
                User(email=OWNER, full_name='Olu Owner', role='super_admin', **staff)])
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    monkeypatch.setattr(security_events, '_session', Session)
    monkeypatch.setattr('backend.app.database.SessionLocal', Session)
    monkeypatch.setattr('backend.app.core.rate_limit.hit', lambda *a, **k: (True, 0))
    audit = []
    monkeypatch.setattr('backend.app.routes.marketing.record_event',
                        lambda action, actor=None, details=None, trace_id=None: audit.append((action, details)))
    yield TestClient(app), db, audit
    app.dependency_overrides.clear(); db.close(); engine.dispose()


def auth(email):
    return {'Authorization': 'Bearer ' + create_access_token({'sub': email})}


def new_campaign(client, who=MGR, **extra):
    body = {'name': 'Remote jobs digest', 'goal': 'More verified sign-ups from Instagram',
            'channels': ['instagram', 'linkedin'], 'starts_on': (TODAY - timedelta(days=2)).isoformat(),
            'ends_on': (TODAY + timedelta(days=10)).isoformat(), **extra}
    r = client.post(f'{BASE}/campaigns', json=body, headers=auth(who))
    assert r.status_code == 201, r.text
    return r.json()


def test_roles_department_and_access(ctx):
    client, db, _ = ctx
    for role in ('head_of_marketing', 'marketing_manager', 'community_manager', 'ambassador_lead',
                 'partnerships_manager', 'growth_analyst', 'social_media_manager'):
        assert departments.ROLE_DEPARTMENT[role] == 'marketing'
        assert 'marketing:read' in DEFAULT_MATRIX[role][1]
        assert role in departments.ROLE_LABELS
    assert departments.DEPARTMENTS['marketing'][0] == 'Marketing'
    assert 'marketing:approve' in DEFAULT_MATRIX['head_of_marketing'][1]
    assert 'marketing:approve' not in DEFAULT_MATRIX['marketing_manager'][1]
    assert 'marketing:manage' not in DEFAULT_MATRIX['growth_analyst'][1]
    for who, code in ((HEAD, 200), (MGR, 200), (SMM, 200), (ANALYST, 200), (COMMUNITY, 200), (OWNER, 200),
                      (PM, 403), (COUNSEL, 403)):
        assert client.get(BASE, headers=auth(who)).status_code == code, who
    assert client.get(BASE).status_code == 401
    body = {'name': 'X'}
    assert client.post(f'{BASE}/campaigns', json=body, headers=auth(ANALYST)).status_code == 403
    assert client.post(f'{BASE}/campaigns', json=body, headers=auth(COMMUNITY)).status_code == 403
    flags = client.get(BASE, headers=auth(MGR)).json()
    assert flags['can_manage'] is True and flags['can_approve'] is False


def test_campaign_workflow_and_audit(ctx):
    client, db, audit = ctx
    c = new_campaign(client)
    assert c['code'] == 'remote-jobs-digest' and c['status'] == 'draft' and c['links'] == []
    assert new_campaign(client)['code'] == 'remote-jobs-digest-2'
    r = client.post(f'{BASE}/campaigns', json={'name': 'Bad', 'code': 'remote-jobs-digest'}, headers=auth(MGR))
    assert r.status_code == 409
    r = client.post(f'{BASE}/campaigns', json={'name': 'Bad', 'channels': ['myspace']}, headers=auth(MGR))
    assert r.status_code == 422
    r = client.post(f'{BASE}/campaigns', json={'name': 'Bad', 'starts_on': '2026-12-10', 'ends_on': '2026-12-01'},
                    headers=auth(MGR))
    assert r.status_code == 422
    # Managers cannot approve; approval needs channels and dates.
    assert client.post(f"{BASE}/campaigns/{c['id']}/approve", headers=auth(MGR)).status_code == 403
    undated = new_campaign(client, name='Undated', starts_on=None, ends_on=None)
    assert client.post(f"{BASE}/campaigns/{undated['id']}/approve", headers=auth(HEAD)).status_code == 409
    r = client.patch(f"{BASE}/campaigns/{c['id']}", json={'name': 'Remote jobs digest (Dec)'}, headers=auth(MGR))
    assert r.status_code == 200 and r.json()['name'] == 'Remote jobs digest (Dec)'
    approved = client.post(f"{BASE}/campaigns/{c['id']}/approve", headers=auth(HEAD)).json()
    assert approved['status'] == 'approved' and approved['display_status'] == 'live'
    assert approved['approved_by'] == 'Hana Head'
    assert [l['channel'] for l in approved['links']] == ['instagram', 'linkedin']
    assert approved['links'][0]['url'].endswith('/api/v1/go/remote-jobs-digest?ch=instagram')
    # Approved campaigns are locked; sending back needs a note and unlocks them.
    assert client.patch(f"{BASE}/campaigns/{c['id']}", json={'name': 'X'}, headers=auth(MGR)).status_code == 409
    assert client.post(f"{BASE}/campaigns/{c['id']}/send-back", json={'note': ' '}, headers=auth(HEAD)).status_code == 422
    back = client.post(f"{BASE}/campaigns/{c['id']}/send-back", json={'note': 'Add TikTok'}, headers=auth(HEAD)).json()
    assert back['status'] == 'draft' and back['review_note'] == 'Add TikTok' and back['approved_by'] is None
    client.post(f"{BASE}/campaigns/{c['id']}/approve", headers=auth(HEAD))
    # Only an approver may cancel an approved campaign.
    assert client.post(f"{BASE}/campaigns/{c['id']}/cancel", headers=auth(MGR)).status_code == 403
    assert client.post(f"{BASE}/campaigns/{c['id']}/cancel", headers=auth(HEAD)).json()['status'] == 'cancelled'
    actions = [a for a, _ in audit]
    for action in ('marketing.campaign_created', 'marketing.campaign_updated', 'marketing.campaign_approved',
                   'marketing.campaign_sent_back', 'marketing.campaign_cancelled'):
        assert action in actions
    assert all(set(d) <= {'campaign_id', 'code', 'fields'} for a, d in audit if a.startswith('marketing.campaign'))


def test_display_status_follows_dates():
    c = MarketingCampaign(status='approved', starts_on=date(2026, 12, 10), ends_on=date(2026, 12, 20))
    assert svc.display_status(c, date(2026, 12, 9)) == 'scheduled'
    assert svc.display_status(c, date(2026, 12, 10)) == 'live'
    assert svc.display_status(c, date(2026, 12, 20)) == 'live'
    assert svc.display_status(c, date(2026, 12, 21)) == 'ended'
    assert svc.display_status(MarketingCampaign(status='draft'), date(2026, 12, 15)) == 'draft'


def test_tracked_link_counts_clicks_and_results(ctx):
    client, db, _ = ctx
    c = new_campaign(client)
    # A draft link is not counted and lands on the home page.
    r = client.get('/api/v1/go/remote-jobs-digest?ch=instagram', headers=CHROME, follow_redirects=False)
    assert r.status_code == 302 and 'utm_campaign' not in r.headers['location']
    client.post(f"{BASE}/campaigns/{c['id']}/approve", headers=auth(HEAD))
    r = client.get('/api/v1/go/REMOTE-JOBS-DIGEST?ch=instagram', headers=CHROME, follow_redirects=False)
    assert r.status_code == 302
    assert r.headers['location'].endswith('/?utm_source=instagram&utm_medium=campaign&utm_campaign=remote-jobs-digest')
    client.get('/api/v1/go/remote-jobs-digest?ch=evil', headers=CHROME, follow_redirects=False)
    # Link previews and scripts are not counted.
    for agent in ('facebookexternalhit/1.1', 'WhatsApp/2.23.20', 'TelegramBot (like TwitterBot)', 'curl/8.0', ''):
        client.get('/api/v1/go/remote-jobs-digest', headers={'user-agent': agent}, follow_redirects=False)
    assert client.get('/api/v1/go/unknown-code', headers=CHROME, follow_redirects=False).status_code == 302
    assert db.query(GrowthCounter).filter_by(kind='campaign_click:remote-jobs-digest').one().count == 2
    # Sign-ups come from stored UTM tags: job seekers only, not staff or employers.
    seekers = [User(email=f's{i}@example.com', hashed_password='x', is_verified=i < 2, signup_utm_campaign=code)
               for i, code in enumerate(['remote-jobs-digest', 'Remote-Jobs-Digest', 'remote-jobs-digest', 'other'])]
    db.add_all(seekers + [User(email='hr@example.com', hashed_password='x', is_hr=True, signup_utm_campaign='remote-jobs-digest')])
    db.commit()
    db.add(Subscription(user_id=seekers[0].id, plan='pro', status='active'))
    db.commit()
    row = next(x for x in client.get(BASE, headers=auth(ANALYST)).json()['campaigns'] if x['id'] == c['id'])
    assert row['results'] == {'clicks': 2, 'signups': 3, 'verified': 2, 'paid': 1}


def test_content_calendar(ctx):
    client, db, audit = ctx
    c = new_campaign(client)
    monday = TODAY - timedelta(days=TODAY.weekday())
    r = client.post(f'{BASE}/posts', json={'day': monday.isoformat(), 'channel': 'linkedin', 'text': 'Job of the day',
                                          'campaign_id': c['id']}, headers=auth(SMM))
    assert r.status_code == 201 and r.json()['campaign'] == 'Remote jobs digest'
    post = r.json()
    assert client.post(f'{BASE}/posts', json={'day': monday.isoformat(), 'channel': 'fax', 'text': 'x'},
                       headers=auth(SMM)).status_code == 422
    assert client.post(f'{BASE}/posts', json={'day': monday.isoformat(), 'channel': 'x', 'text': 'x', 'campaign_id': 999},
                       headers=auth(SMM)).status_code == 404
    client.post(f'{BASE}/posts', json={'day': (monday + timedelta(days=7)).isoformat(), 'channel': 'x', 'text': 'Next week'},
                headers=auth(SMM))
    week = client.get(f'{BASE}/calendar?week={(monday + timedelta(days=3)).isoformat()}', headers=auth(ANALYST)).json()
    assert week['week_start'] == monday.isoformat() and [p['text'] for p in week['posts']] == ['Job of the day']
    assert client.patch(f"{BASE}/posts/{post['id']}", json={'post_url': 'http://x'}, headers=auth(SMM)).status_code == 422
    done = client.patch(f"{BASE}/posts/{post['id']}", json={'status': 'posted', 'post_url': 'https://linkedin.com/p/1'},
                        headers=auth(SMM)).json()
    assert done['status'] == 'posted'
    # Posted items are a record: they cannot be rewritten or deleted.
    assert client.patch(f"{BASE}/posts/{post['id']}", json={'text': 'changed'}, headers=auth(SMM)).status_code == 409
    assert client.delete(f"{BASE}/posts/{post['id']}", headers=auth(SMM)).status_code == 409
    # ...and cannot be switched back to planned to get round that.
    assert client.patch(f"{BASE}/posts/{post['id']}", json={'status': 'planned'}, headers=auth(SMM)).status_code == 409
    assert client.patch(f"{BASE}/posts/{post['id']}", json={'status': 'skipped'}, headers=auth(SMM)).status_code == 409
    assert client.delete(f"{BASE}/posts/{post['id']}", headers=auth(SMM)).status_code == 409
    assert db.get(MarketingPost, post['id']).status == 'posted'
    planned = client.post(f'{BASE}/posts', json={'day': monday.isoformat(), 'channel': 'x', 'text': 'Draft'},
                          headers=auth(SMM)).json()
    assert client.delete(f"{BASE}/posts/{planned['id']}", headers=auth(SMM)).status_code == 204
    assert client.post(f'{BASE}/posts', json={'day': monday.isoformat(), 'channel': 'x', 'text': 'x'},
                       headers=auth(ANALYST)).status_code == 403
    assert {'marketing.post_planned', 'marketing.post_updated', 'marketing.post_deleted'} <= {a for a, _ in audit}
    assert all('text' not in (d or {}) for a, d in audit)


def test_feature_promotion(ctx):
    client, db, audit = ctx
    f = client.post(f'{BASE}/features', json={'name': 'Resume Studio', 'wording': 'One-page exports in one click.'},
                    headers=auth(MGR)).json()
    assert f['status'] == 'draft'
    assert client.post(f"{BASE}/features/{f['id']}/promoted", json={'day': TODAY.isoformat()},
                       headers=auth(MGR)).status_code == 409
    assert client.post(f"{BASE}/features/{f['id']}/approve", headers=auth(MGR)).status_code == 403
    approved = client.post(f"{BASE}/features/{f['id']}/approve", headers=auth(HEAD)).json()
    assert approved['status'] == 'approved' and approved['approved_by'] == 'Hana Head'
    future = (TODAY + timedelta(days=1)).isoformat()
    assert client.post(f"{BASE}/features/{f['id']}/promoted", json={'day': future}, headers=auth(MGR)).status_code == 422
    done = client.post(f"{BASE}/features/{f['id']}/promoted", json={'day': TODAY.isoformat()}, headers=auth(MGR)).json()
    assert done['last_promoted_on'] == TODAY.isoformat()
    # New wording needs a new approval.
    edited = client.patch(f"{BASE}/features/{f['id']}", json={'wording': 'Now with two-page exports.'},
                          headers=auth(MGR)).json()
    assert edited['status'] == 'draft' and edited['approved_by'] is None
    assert {'marketing.feature_added', 'marketing.feature_approved', 'marketing.feature_promoted',
            'marketing.feature_updated'} <= {a for a, _ in audit}


def test_erasing_staff_keeps_marketing_records(ctx):
    client, db, _ = ctx
    c = new_campaign(client)
    client.post(f"{BASE}/campaigns/{c['id']}/approve", headers=auth(HEAD))
    client.post(f'{BASE}/posts', json={'day': TODAY.isoformat(), 'channel': 'x', 'text': 'Hi'}, headers=auth(MGR))
    from backend.app.services.privacy import erase_user
    for email in (MGR, HEAD):
        erase_user(db, db.query(User).filter_by(email=email).one(), requested_by='test')
    db.expire_all()
    campaign = db.get(MarketingCampaign, c['id'])
    assert campaign.owner_id is None and campaign.created_by is None and campaign.approved_by is None
    assert db.query(MarketingPost).one().created_by is None
