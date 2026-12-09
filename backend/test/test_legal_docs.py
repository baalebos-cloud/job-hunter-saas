"""Legal documents: starter drafts until published, the review workflow (a second person
approves, only General Counsel publishes; the Privacy Officer publishes privacy documents),
scheduled publishing, archived versions, and material-change notices to members."""
import secrets
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.database import Base, get_db
from backend.app.main import app
from backend.app.models.legal import LegalDocumentVersion, LegalNoticeDismissal
from backend.app.models.registry import import_all_models
from backend.app.models.user import User
from backend.app.services import legal_docs, security_events
from backend.app.services.auth_service import create_access_token

LEGAL, GC, PRIVACY, VIEWER = 'counsel@example.com', 'gc@example.com', 'privacy@example.com', 'viewer@example.com'
SEEKER, EMPLOYER = 'seeker@example.com', 'employer@example.com'
LONG = 'These terms apply to every Baalebos account. ' * 3
EARLIER = datetime.utcnow() - timedelta(days=30)


@pytest.fixture
def ctx(monkeypatch):
    import_all_models()
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    staff = dict(hashed_password=secrets.token_urlsafe(), is_verified=True, totp_enabled_at=datetime.utcnow(),
                 created_at=EARLIER)
    db.add_all([User(email=LEGAL, full_name='Lee Counsel', role='legal_counsel', **staff),
                User(email=GC, full_name='Grace Head', role='general_counsel', **staff),
                User(email=PRIVACY, full_name='Pat Privacy', role='privacy_officer', **staff),
                User(email=VIEWER, full_name='Val Viewer', role='legal_viewer', **staff),
                User(email=SEEKER, hashed_password=secrets.token_urlsafe(), is_verified=True, created_at=EARLIER),
                User(email=EMPLOYER, hashed_password=secrets.token_urlsafe(), is_verified=True, is_hr=True,
                     hr_approved=True, created_at=EARLIER)])
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    monkeypatch.setattr(security_events, '_session', Session)
    monkeypatch.setattr('backend.app.database.SessionLocal', Session)
    yield TestClient(app), db
    app.dependency_overrides.clear(); db.close(); engine.dispose()


@pytest.fixture
def client(ctx):
    return ctx[0]


def auth(email):
    return {'Authorization': 'Bearer ' + create_access_token({'sub': email})}


def doc(client, slug, who=LEGAL):
    return next(d for d in client.get('/api/v1/console/legal', headers=auth(who)).json() if d['slug'] == slug)


def step(client, slug, action, who, **body):
    return client.post(f'/api/v1/console/legal/{slug}/{action}', json=body, headers=auth(who))


def approved(client, slug='terms', body=LONG, author=LEGAL, approver=GC):
    assert client.put(f'/api/v1/console/legal/{slug}', json={'title': legal_docs.DOCS[slug], 'body': body},
                      headers=auth(author)).status_code == 200
    assert step(client, slug, 'submit', author).status_code == 200
    res = step(client, slug, 'approve', approver)
    assert res.status_code == 200, res.text
    return res.json()


def test_starter_documents_show_as_drafts_and_new_documents_stay_hidden(client):
    docs = client.get('/api/v1/legal').json()
    assert [d['slug'] for d in docs] == ['terms', 'privacy', 'cookies', 'refunds', 'acceptable-use']
    assert all(d['draft'] for d in docs)
    privacy = client.get('/api/v1/legal/privacy').json()
    assert privacy['title'] == 'Privacy Policy' and 'Nigeria Data Protection Act 2023' in privacy['body']
    for slug in ('employer-terms', 'ai-use', 'dpa'):                 # no invented text: hidden until published
        assert client.get(f'/api/v1/legal/{slug}').status_code == 404
        console = doc(client, slug)
        assert console['body'] == '' and not console['has_starter']
    assert client.get('/api/v1/legal/secret').status_code == 404


def test_counsel_drafts_and_submits_and_general_counsel_approves_and_publishes(client):
    saved = client.put('/api/v1/console/legal/terms', json={'title': 'Terms & Conditions', 'body': LONG},
                       headers=auth(LEGAL)).json()
    assert saved['status'] == 'draft' and saved['can']['submit'] and not saved['can']['publish']
    assert client.get('/api/v1/legal/terms').json()['draft'] is True           # not public until published
    submitted = step(client, 'terms', 'submit', LEGAL).json()
    assert submitted['status'] == 'in_review' and submitted['working']['submitted_by'] == 'Lee Counsel'
    assert client.put('/api/v1/console/legal/terms', json={'title': 'Terms & Conditions', 'body': LONG + 'x'},
                      headers=auth(LEGAL)).status_code == 409                  # locked while in review
    assert step(client, 'terms', 'approve', LEGAL).status_code == 403           # counsel cannot approve
    assert step(client, 'terms', 'approve', GC).json()['status'] == 'approved'
    assert step(client, 'terms', 'publish', LEGAL).status_code == 403           # nor publish
    live = step(client, 'terms', 'publish', GC, note='First approved version').json()
    assert live['published_version'] == 1 and live['status'] is None
    public = client.get('/api/v1/legal/terms').json()
    assert public['draft'] is False and public['version'] == 1 and LONG.strip() in public['body']

    approved(client, body=LONG + '\n\nNew clause on refunds.')
    second = step(client, 'terms', 'publish', GC).json()
    assert [(h['version'], h['status']) for h in second['history']] == [(2, 'published'), (1, 'archived')]
    assert second['history'][1]['note'] == 'First approved version'
    assert second['history'][0]['approved_by'] == 'Grace Head' and second['history'][0]['edited_by'] == 'Lee Counsel'
    assert client.get('/api/v1/legal/terms').json()['version'] == 2


def test_a_second_person_must_approve_and_send_backs_need_a_reason(client):
    client.put('/api/v1/console/legal/refunds', json={'title': 'Refund Policy', 'body': LONG}, headers=auth(GC))
    own = step(client, 'refunds', 'submit', GC).json()
    assert own['own_version'] and not own['can']['approve']
    res = step(client, 'refunds', 'approve', GC)
    assert res.status_code == 409 and 'second person' in res.json()['detail']
    assert step(client, 'refunds', 'reject', GC, note='').status_code == 422
    back = step(client, 'refunds', 'reject', GC, note='Add the 14-day window').json()
    assert back['status'] == 'draft' and back['working']['review_note'] == 'Add the 14-day window'
    step(client, 'refunds', 'submit', GC)
    assert step(client, 'refunds', 'withdraw', LEGAL).json()['status'] == 'draft'
    assert step(client, 'refunds', 'approve', GC).status_code == 409            # nothing in review now


def test_privacy_officer_publishes_privacy_documents_only(client):
    approved(client, 'privacy', author=PRIVACY)
    assert step(client, 'privacy', 'publish', PRIVACY).json()['published_version'] == 1
    approved(client, 'dpa', body='This Data Processing Addendum applies to employers. ' * 2, author=PRIVACY)
    assert step(client, 'dpa', 'publish', PRIVACY).status_code == 200
    assert client.get('/api/v1/legal/dpa').json()['version'] == 1                # now public
    assert 'dpa' in [d['slug'] for d in client.get('/api/v1/legal').json()]
    approved(client, 'terms', author=PRIVACY)
    res = step(client, 'terms', 'publish', PRIVACY)
    assert res.status_code == 403 and 'General Counsel' in res.json()['detail']


def test_viewer_reads_everything_and_changes_nothing(client):
    approved(client)
    view = doc(client, 'terms', VIEWER)
    assert view['status'] == 'approved' and not any(view['can'].values())
    assert client.put('/api/v1/console/legal/terms', json={'title': 'Terms', 'body': LONG},
                      headers=auth(VIEWER)).status_code == 403
    for action in ('submit', 'approve', 'publish', 'withdraw'):
        assert step(client, 'terms', action, VIEWER).status_code == 403
    assert client.get('/api/v1/console/legal', headers=auth(SEEKER)).status_code == 403


def test_scheduled_publishing_goes_live_on_the_tick(ctx):
    client, db = ctx
    approved(client)
    when = datetime.utcnow() + timedelta(days=2)
    scheduled = step(client, 'terms', 'publish', GC, scheduled_for=when.isoformat() + 'Z',
                     effective_at=(when + timedelta(days=30)).isoformat() + 'Z').json()
    assert scheduled['status'] == 'approved' and scheduled['working']['scheduled_for']
    assert scheduled['can']['cancel_schedule'] and not scheduled['can']['publish']
    assert client.get('/api/v1/legal/terms').json()['draft'] is True
    assert legal_docs.publish_due(db, datetime.utcnow()) == []
    went = legal_docs.publish_due(db, when + timedelta(minutes=1)); db.commit()
    assert [r.version for r in went] == [1]
    public = client.get('/api/v1/legal/terms').json()
    assert public['version'] == 1 and public['effective_at'].startswith((when + timedelta(days=30)).date().isoformat())

    approved(client, body=LONG + ' Updated.')
    step(client, 'terms', 'publish', GC, scheduled_for=(datetime.utcnow() + timedelta(hours=3)).isoformat() + 'Z')
    cancelled = step(client, 'terms', 'cancel-schedule', GC).json()
    assert cancelled['status'] == 'approved' and cancelled['can']['publish']
    assert step(client, 'terms', 'publish', GC, scheduled_for=(datetime.utcnow() - timedelta(days=1)).isoformat() + 'Z'
                ).status_code == 422


def test_material_change_shows_a_banner_and_emails_members_once(ctx, monkeypatch):
    client, db = ctx
    sent = []
    monkeypatch.setattr('backend.app.services.support._deliver', lambda to, subject, body, **k: sent.append((to, subject)) or True)
    approved(client)
    step(client, 'terms', 'publish', GC, material=True, note='New dispute clause')
    notices = client.get('/api/v1/legal/notices/current', headers=auth(SEEKER)).json()['notices']
    assert [(n['slug'], n['version'], n['note']) for n in notices] == [('terms', 1, 'New dispute clause')]
    newcomer = User(email='new@example.com', hashed_password='x', is_verified=True); db.add(newcomer); db.commit()
    assert client.get('/api/v1/legal/notices/current', headers=auth('new@example.com')).json()['notices'] == []

    assert legal_docs.send_notices(db, limit=3) == 3
    assert legal_docs.send_notices(db, limit=3) == 3
    assert legal_docs.send_notices(db) == 0                          # done: nobody is emailed twice
    recipients = [to for to, _ in sent]
    assert sorted(recipients) == sorted({LEGAL, GC, PRIVACY, VIEWER, SEEKER, EMPLOYER})
    assert sent[0][1] == 'We updated our Terms & Conditions'

    closed = client.post(f"/api/v1/legal/notices/{notices[0]['id']}/dismiss", headers=auth(SEEKER)).json()
    assert closed['notices'] == [] and db.query(LegalNoticeDismissal).count() == 1

    sent.clear()
    approved(client, 'employer-terms', body='These Employer Terms apply to companies hiring on Baalebos. ' * 2)
    step(client, 'employer-terms', 'publish', GC, material=True)
    legal_docs.send_notices(db)
    assert [to for to, _ in sent] == [EMPLOYER]                      # employer documents go to employers only
    assert client.get('/api/v1/legal/notices/current', headers=auth(SEEKER)).json()['notices'] == []


def test_minor_changes_send_nothing(ctx, monkeypatch):
    client, db = ctx
    sent = []
    monkeypatch.setattr('backend.app.services.support._deliver', lambda *a, **k: sent.append(a) or True)
    approved(client)
    step(client, 'terms', 'publish', GC)
    assert legal_docs.send_notices(db) == 0 and sent == []
    assert client.get('/api/v1/legal/notices/current', headers=auth(SEEKER)).json()['notices'] == []
    assert db.query(LegalDocumentVersion).filter_by(status='published').one().notice_done_at is not None
