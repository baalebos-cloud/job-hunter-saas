"""Compliance register and feature sign-offs: who can read and edit, owners come from the
Legal team, every change is kept, suggested entries add names only (never a status),
reminders go out once per review date, and sign-off decisions follow their rules."""
import secrets
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.database import Base, get_db
from backend.app.main import app
from backend.app.models.company import Company, CompanyMember
from backend.app.models.compliance import ComplianceChange, ComplianceItem, FeatureSignoff
from backend.app.models.registry import import_all_models
from backend.app.models.user import User
from backend.app.services import compliance, security_events
from backend.app.services.auth_service import create_access_token

GC, OFFICER, PRIVACY, COUNSEL, VIEWER = ('gc@example.com', 'officer@example.com', 'privacy@example.com',
                                         'counsel@example.com', 'viewer@example.com')
PM, SEEKER, ADMIN = 'pm@example.com', 'seeker@example.com', 'admin@acme.example'
BASE = '/api/v1/console/compliance'


@pytest.fixture
def ctx(monkeypatch):
    import_all_models()
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    staff = dict(hashed_password=secrets.token_urlsafe(), is_verified=True, totp_enabled_at=datetime.utcnow())
    db.add_all([User(email=GC, full_name='Grace Head', role='general_counsel', **staff),
                User(email=OFFICER, full_name='Olu Officer', role='compliance_officer', **staff),
                User(email=PRIVACY, full_name='Pat Privacy', role='privacy_officer', **staff),
                User(email=COUNSEL, full_name='Lee Counsel', role='legal_counsel', **staff),
                User(email=VIEWER, full_name='Val Viewer', role='legal_viewer', **staff),
                User(email=PM, full_name='Pam Product', role='product_manager', **staff),
                User(email=SEEKER, hashed_password=secrets.token_urlsafe(), is_verified=True),
                User(email=ADMIN, full_name='Ada Admin', hashed_password=secrets.token_urlsafe(), is_verified=True,
                     is_hr=True, hr_approved=True)])
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    monkeypatch.setattr(security_events, '_session', Session)
    monkeypatch.setattr('backend.app.database.SessionLocal', Session)
    sent = []
    monkeypatch.setattr('backend.app.services.support._deliver',
                        lambda to, subject, body, **k: sent.append({'to': to, 'subject': subject, 'body': body}) or True)
    yield TestClient(app), db, sent
    app.dependency_overrides.clear(); db.close(); engine.dispose()


def auth(email):
    return {'Authorization': 'Bearer ' + create_access_token({'sub': email})}


def uid(db, email):
    return db.query(User).filter_by(email=email).one().id


def test_who_can_read_and_edit_the_register(ctx):
    client, db, _ = ctx
    for who in (GC, OFFICER, PRIVACY, COUNSEL, VIEWER):
        assert client.get(f'{BASE}/register', headers=auth(who)).status_code == 200, who
    for who in (PM, SEEKER):
        assert client.get(f'{BASE}/register', headers=auth(who)).status_code == 403, who
    body = {'title': 'EU AI Act', 'source': 'Regulation (EU) 2024/1689'}
    for who in (COUNSEL, VIEWER, PM):
        assert client.post(f'{BASE}/register', json=body, headers=auth(who)).status_code == 403, who
    for who in (GC, OFFICER, PRIVACY):
        assert client.post(f'{BASE}/register', json={**body, 'title': f'Entry by {who}'},
                           headers=auth(who)).status_code == 201, who
    assert client.get(f'{BASE}/register', headers=auth(VIEWER)).json()['can_manage'] is False
    assert client.get(f'{BASE}/register', headers=auth(PRIVACY)).json()['can_manage'] is True


def test_entries_validate_owner_and_keep_every_change(ctx):
    client, db, _ = ctx
    owners = client.get(f'{BASE}/register', headers=auth(GC)).json()['owners']
    assert {o['name'] for o in owners} == {'Grace Head', 'Olu Officer', 'Pat Privacy', 'Lee Counsel', 'Val Viewer'}
    assert all(set(o) == {'id', 'name'} for o in owners)               # names only, no emails

    bad = [{'title': 'x'}, {'title': 'GDPR', 'status': 'done'}, {'title': 'GDPR', 'features': ['nope']},
           {'title': 'GDPR', 'owner_id': uid(db, PM)}, {'title': 'GDPR', 'owner_id': uid(db, SEEKER)},
           {'title': 'GDPR', 'evidence': [{'label': 'x', 'url': 'javascript:alert(1)'}]}]
    for body in bad:
        assert client.post(f'{BASE}/register', json=body, headers=auth(GC)).status_code == 422, body

    res = client.post(f'{BASE}/register', headers=auth(GC), json={
        'title': 'GDPR', 'source': 'Regulation (EU) 2016/679', 'owner_id': uid(db, COUNSEL),
        'review_date': (date.today() + timedelta(days=30)).isoformat(), 'features': ['payments', 'analytics'],
        'evidence': [{'label': 'Records of processing', 'url': 'https://docs.example.com/ropa'}]})
    assert res.status_code == 201, res.text
    item = res.json()['items'][0]
    assert item['status'] == 'not_assessed' and item['owner_name'] == 'Lee Counsel'
    assert item['features'] == ['analytics', 'payments']               # stored in the list's order

    res = client.put(f"{BASE}/register/{item['id']}", headers=auth(OFFICER),
                     json={'status': 'in_progress', 'owner_id': uid(db, PRIVACY)})
    assert res.status_code == 200
    assert client.put(f"{BASE}/register/{item['id']}", headers=auth(OFFICER), json={'status': 'in_progress'}
                      ).status_code == 200                              # no change: nothing recorded
    assert client.put(f'{BASE}/register/999', headers=auth(GC), json={'status': 'compliant'}).status_code == 404

    hist = client.get(f"{BASE}/register/{item['id']}/history", headers=auth(VIEWER)).json()
    assert len(hist) == 2
    assert hist[0]['by'] == 'Olu Officer'
    assert hist[0]['changes'] == {'status': ['not_assessed', 'in_progress'], 'owner': ['Lee Counsel', 'Pat Privacy']}
    assert hist[1]['changes']['created'] is True


def test_suggested_entries_add_names_only_once(ctx):
    client, db, _ = ctx
    res = client.post(f'{BASE}/register/suggested', headers=auth(GC)).json()
    assert res['added'] == len(compliance.SUGGESTED)
    assert {i['status'] for i in res['items']} == {'not_assessed'}       # the app never marks anything Compliant
    assert all(i['owner_id'] is None and i['notes'] is None and i['review_date'] is None for i in res['items'])
    assert client.post(f'{BASE}/register/suggested', headers=auth(GC)).json()['added'] == 0


def test_overdue_first_and_reminders_once_per_date(ctx):
    client, db, sent = ctx
    today = date(2026, 12, 9)
    owner = uid(db, COUNSEL)
    late = compliance.create(db, {'title': 'Cookies and analytics consent', 'owner_id': owner,
                                  'review_date': today - timedelta(days=2)}, owner)
    soon = compliance.create(db, {'title': 'GDPR', 'owner_id': owner, 'review_date': today + timedelta(days=10)}, owner)
    far = compliance.create(db, {'title': 'EU AI Act', 'owner_id': owner, 'review_date': today + timedelta(days=60)}, owner)
    db.commit()
    views = compliance.list_items(db, today)
    assert [v['title'] for v in views] == ['Cookies and analytics consent', 'GDPR', 'EU AI Act']
    assert views[0]['overdue'] is True and views[1]['days_left'] == 10

    now = datetime(2026, 12, 9, 8)
    assert compliance.send_reminders(db, now) == 2                       # overdue + 10 days; 60 days waits
    assert {m['to'] for m in sent} == {COUNSEL}
    assert any('was due for review on 07 December 2026' in m['body'] for m in sent)
    assert compliance.send_reminders(db, now) == 0                       # once per date
    assert compliance.send_reminders(db, now + timedelta(days=7)) == 1   # GDPR now 3 days away
    assert compliance.send_reminders(db, now + timedelta(days=8)) == 0
    far.review_date = today + timedelta(days=5)                          # a moved date gets a fresh reminder
    db.commit()
    assert compliance.send_reminders(db, now) == 1
    assert late.reminded_3_for == late.review_date and soon.reminded_3_for == soon.review_date


def test_signoff_rules_and_withdrawal_notice(ctx):
    client, db, sent = ctx
    item = compliance.create(db, {'title': 'NYC Local Law 144'}, uid(db, GC))
    company = Company(name='Acme', ai_interviews_enabled=False)
    db.add(company)
    db.flush()
    db.add(CompanyMember(company_id=company.id, user_id=uid(db, ADMIN), email=ADMIN, email_canonical=ADMIN,
                         role='admin', status='active'))
    db.commit()
    url = f'{BASE}/signoffs/ai_interviews'
    view = client.get(f'{BASE}/signoffs', headers=auth(VIEWER)).json()
    assert view['can_decide'] is False and view['features'][0]['status'] == 'pending'
    for who in (PRIVACY, COUNSEL, VIEWER, PM):
        assert client.post(f'{url}/approve', json={}, headers=auth(who)).status_code == 403, who
    assert client.post(f'{url}/reject', json={'note': ''}, headers=auth(GC)).status_code == 422
    assert client.post(f'{url}/withdraw', json={'note': 'nope'}, headers=auth(GC)).status_code == 409
    assert client.post(f'{url}/approve', json={'item_ids': [999]}, headers=auth(GC)).status_code == 422
    assert client.post(f'{BASE}/signoffs/resume_ai/approve', json={}, headers=auth(GC)).status_code == 404

    res = client.post(f'{url}/approve', json={'note': 'Checked LL144 notice wording', 'item_ids': [item.id]},
                      headers=auth(OFFICER))
    assert res.status_code == 200, res.text
    feature = res.json()['features'][0]
    assert feature['status'] == 'approved' and feature['history'][0]['by'] == 'Olu Officer'
    assert feature['history'][0]['items'] == [{'id': item.id, 'title': 'NYC Local Law 144'}]
    assert compliance.feature_approved(db, 'ai_interviews') is True
    assert client.post(f'{url}/approve', json={}, headers=auth(GC)).status_code == 409
    assert client.post(f'{url}/reject', json={'note': 'Changed my mind'}, headers=auth(GC)).status_code == 409

    company.ai_interviews_enabled = True
    db.commit()
    res = client.post(f'{url}/withdraw', json={'note': 'Pending EU AI Act review'}, headers=auth(GC))
    assert res.status_code == 200
    assert res.json()['features'][0]['status'] == 'withdrawn'
    assert compliance.feature_approved(db, 'ai_interviews') is False
    notice = [m for m in sent if m['to'] == ADMIN]
    assert len(notice) == 1 and 'can still finish it' in notice[0]['body']
    assert 'Pending EU AI Act review' not in notice[0]['body']          # internal notes stay internal


def test_erasure_keeps_the_record_without_the_person(ctx):
    client, db, _ = ctx
    from backend.app.services.privacy import erase_user
    counsel = db.query(User).filter_by(email=COUNSEL).one()
    item = compliance.create(db, {'title': 'GDPR', 'owner_id': counsel.id}, counsel.id)
    compliance.decide(db, 'ai_interviews', 'approved', counsel.id)
    db.commit()
    erase_user(db, counsel, requested_by='test')
    db.expire_all()
    assert db.get(ComplianceItem, item.id).owner_id is None and db.get(ComplianceItem, item.id).created_by is None
    assert db.query(ComplianceChange).filter(ComplianceChange.user_id.isnot(None)).count() == 0
    assert db.query(FeatureSignoff).one().decided_by is None
