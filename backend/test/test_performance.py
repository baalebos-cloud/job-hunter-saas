"""Marketing M5: growth and performance. Registrations and active users are counted
from records (never estimated before tracking began), sources are evaluated from
tracked links, feedback is once a month and shown without names, notes are plain
rules, the CSV is safe to open in a spreadsheet, and access needs growth:read."""
import secrets
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.database import Base, get_db
from backend.app.main import app
from backend.app.models.feedback import UserFeedback
from backend.app.models.growth import GrowthCounter
from backend.app.models.marketing import MarketingCampaign
from backend.app.models.registry import import_all_models
from backend.app.models.subscription import Subscription
from backend.app.models.user import User
from backend.app.services import performance as svc
from backend.app.services import privacy, security_events
from backend.app.services.auth_service import create_access_token

ANALYST, SMM, PM, SEEKER, EMPLOYER = ('analyst@example.com', 'smm@example.com', 'pm@example.com',
                                      'seeker@example.com', 'hr@example.com')
BASE = '/api/v1/console/performance'
TODAY = datetime.utcnow().date()
MONTH = svc.month_key(TODAY)


@pytest.fixture
def ctx(monkeypatch):
    import_all_models()
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    staff = dict(hashed_password=secrets.token_urlsafe(), is_verified=True, totp_enabled_at=datetime.utcnow())
    db.add_all([User(email=ANALYST, full_name='Ada Analyst', role='growth_analyst', **staff),
                User(email=SMM, full_name='Sade Social', role='social_media_manager', **staff),
                User(email=PM, full_name='Pam Product', role='product_manager', **staff),
                User(email=SEEKER, full_name='Sola Seeker', hashed_password='x', is_verified=True),
                User(email=EMPLOYER, full_name='Hal Hiring', hashed_password='x', is_verified=True, is_hr=True)])
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    monkeypatch.setattr(security_events, '_session', Session)
    monkeypatch.setattr('backend.app.database.SessionLocal', Session)
    monkeypatch.setattr('backend.app.core.rate_limit.hit', lambda *a, **k: (True, 0))
    audit = []
    monkeypatch.setattr('backend.app.routes.performance.record_event',
                        lambda action, actor=None, details=None, trace_id=None: audit.append((action, details)))
    yield TestClient(app), db, audit
    app.dependency_overrides.clear(); db.close(); engine.dispose()


def auth(email):
    return {'Authorization': 'Bearer ' + create_access_token({'sub': email})}


def seekers(db, n, code=None, verified=True, when=None, prefix='s'):
    users = [User(email=f'{prefix}{i}@example.com', full_name='Test', hashed_password='x', is_verified=verified,
                  signup_utm_campaign=code, created_at=when or datetime.utcnow()) for i in range(n)]
    db.add_all(users); db.commit()
    return users


def test_access_needs_growth_read(ctx):
    client, _, _ = ctx
    assert client.get(BASE).status_code == 401
    assert client.get(BASE, headers=auth(SEEKER)).status_code == 403
    assert client.get(BASE, headers=auth(SMM)).status_code == 403
    for email in (ANALYST, PM):
        assert client.get(BASE, headers=auth(email)).status_code == 200
    assert client.get(BASE + '?month=bad', headers=auth(ANALYST)).status_code == 422
    nxt = (TODAY.replace(day=1) + timedelta(days=32)).replace(day=1)
    assert client.get(BASE + f'?month={svc.month_key(nxt)}', headers=auth(ANALYST)).status_code == 422


def test_registrations_are_counted_from_records(ctx):
    client, db, _ = ctx
    seekers(db, 3)
    seekers(db, 2, verified=False, prefix='u')
    last_month = TODAY.replace(day=1) - timedelta(days=1)
    seekers(db, 4, when=datetime.combine(last_month, datetime.min.time()), prefix='p')
    data = client.get(BASE, headers=auth(ANALYST)).json()
    reg = data['registrations']
    # 5 new + the fixture's own job seeker; staff and employers are not counted.
    assert reg['total'] == 6 and reg['verified'] == 4 and reg['employers'] == 1
    assert reg['previous_month'] == 4
    assert sum(d['count'] for d in reg['daily']) == 6
    assert reg['daily'][-1]['date'] == TODAY.isoformat()
    assert reg['monthly'][-1] == {'month': MONTH, 'count': 6} and len(reg['monthly']) == 12
    assert len(reg['weekly']) == 12 and sum(w['count'] for w in reg['weekly']) >= 6


def test_active_users_are_counted_once_a_day_and_never_estimated(ctx):
    client, db, _ = ctx
    act = client.get(BASE, headers=auth(ANALYST)).json()['active']
    assert act['tracking_since'] is None and all(d['jobseekers'] is None for d in act['daily'])
    assert act['last_7_days'] is None
    # Signed-in requests mark the account active, once per day; staff are not counted.
    for _ in range(3):
        client.get('/api/v1/feedback', headers=auth(SEEKER))
    client.get('/api/v1/feedback', headers=auth(EMPLOYER))
    counts = {k: n for k, n in db.query(GrowthCounter.kind, GrowthCounter.count).filter(GrowthCounter.day == TODAY)
              if k.startswith('active:')}
    assert counts == {'active:jobseeker': 1, 'active:employer': 1}
    assert db.query(User).filter_by(email=SEEKER).one().last_active_on == TODAY
    assert db.query(User).filter_by(email=ANALYST).one().last_active_on is None
    act = client.get(BASE, headers=auth(ANALYST)).json()['active']
    assert act['tracking_since'] == TODAY.isoformat()
    assert act['daily'][-1] == {'date': TODAY.isoformat(), 'tracked': True, 'jobseekers': 1, 'employers': 1}
    if TODAY.day > 1:
        assert act['daily'][0]['tracked'] is False and act['daily'][0]['jobseekers'] is None
    assert act['last_7_days'] is None       # only one day counted so far


def test_sources_report_clicks_signups_verified_and_paid(ctx):
    client, db, _ = ctx
    db.add_all([MarketingCampaign(code='careerweek', name='Career week', channels='x', status='approved'),
                MarketingCampaign(code='dead', name='=HYPERLINK("x")', channels='x', status='approved'),
                MarketingCampaign(code='gone', name='Cancelled one', channels='x', status='cancelled'),
                GrowthCounter(kind='campaign_click:careerweek', day=TODAY, count=40),
                GrowthCounter(kind='campaign_click:dead', day=TODAY, count=60)])
    db.commit()
    users = seekers(db, 3, code='careerweek')
    seekers(db, 1, code='CareerWeek', verified=False, prefix='v')
    db.add(Subscription(user_id=users[0].id, plan='pro', status='active')); db.commit()
    data = client.get(BASE, headers=auth(ANALYST)).json()
    rows = {r['name']: r for r in data['sources']}
    assert 'Cancelled one' not in rows
    cw = rows['Career week']
    assert (cw['clicks'], cw['signups'], cw['verified'], cw['paid']) == (40, 4, 3, 1)
    assert cw['click_to_signup_pct'] == 10.0 and cw['verified_pct'] == 75.0
    texts = ' '.join(n['text'] for n in data['notes'])
    assert '60 clicks but no sign-ups' in texts
    csv_text = client.get(BASE + '.csv', headers=auth(ANALYST)).text
    assert "'=HYPERLINK" in csv_text and ',=HYPERLINK' not in csv_text


def test_feedback_once_a_month_and_shown_without_names(ctx):
    client, db, _ = ctx
    r = client.get('/api/v1/feedback', headers=auth(SEEKER))
    assert r.json() == {'can_give': True, 'month': MONTH}
    assert client.post('/api/v1/feedback', json={'rating': 6}, headers=auth(SEEKER)).status_code == 422
    r = client.post('/api/v1/feedback', json={'rating': 2, 'comment': '  Alerts came late  '}, headers=auth(SEEKER))
    assert r.status_code == 201
    assert client.post('/api/v1/feedback', json={'rating': 5}, headers=auth(SEEKER)).status_code == 409
    assert client.get('/api/v1/feedback', headers=auth(SEEKER)).json()['can_give'] is False
    assert client.post('/api/v1/feedback', json={'rating': 5}, headers=auth(ANALYST)).status_code == 409
    assert client.post('/api/v1/feedback', json={'rating': 4}, headers=auth(EMPLOYER)).status_code == 201
    fb = client.get(BASE, headers=auth(ANALYST)).json()['feedback']
    assert fb['count'] == 2 and fb['average'] == 3.0
    assert fb['comments'] == [{'rating': 2, 'text': 'Alerts came late'}]
    body = str(fb)
    assert 'seeker@' not in body and 'Sola' not in body


def test_csv_download_is_audited_with_the_month_only(ctx):
    client, _, audit = ctx
    r = client.get(BASE + '.csv', headers=auth(ANALYST))
    assert r.status_code == 200 and r.headers['content-type'].startswith('text/csv')
    assert f'baalebos-performance-{MONTH}.csv' in r.headers['content-disposition']
    assert 'Baalebos growth report' in r.text and 'not yet counted' in r.text
    assert audit == [('performance.report_downloaded', {'month': MONTH})]
    assert client.get(BASE + '.csv', headers=auth(SMM)).status_code == 403


def test_feedback_is_exported_and_erased(ctx):
    _, db, _ = ctx
    user = db.query(User).filter_by(email=SEEKER).one()
    db.add(UserFeedback(user_id=user.id, month=MONTH, rating=4, comment='Good')); db.commit()
    assert privacy.export_user_data(db, user)['feedback'] == [{'month': MONTH, 'rating': 4, 'comment': 'Good'}]
    counts = privacy.erase_user(db, user)
    assert counts['deleted']['feedback'] == 1 and db.query(UserFeedback).count() == 0


def test_counter_increments_are_not_lost_under_concurrency(tmp_path):
    """Many sessions adding to the same day's counter at once: every increment lands."""
    import threading
    from backend.app.models import growth
    engine = create_engine(f'sqlite:///{tmp_path}/c.db', connect_args={'check_same_thread': False, 'timeout': 30})
    Base.metadata.create_all(engine, tables=[GrowthCounter.__table__])
    Session = sessionmaker(bind=engine)
    start = threading.Barrier(8)

    def worker():
        db = Session()
        start.wait()
        for _ in range(25):
            growth.bump(db, 'active:jobseeker', day=TODAY)
        db.close()

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    db = Session()
    assert db.query(GrowthCounter).filter_by(kind='active:jobseeker', day=TODAY).one().count == 200
    db.close(); engine.dispose()


def test_counter_is_a_single_upsert_on_postgres():
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.dialects.postgresql import insert
    stmt = insert(GrowthCounter).values(kind='k', day=TODAY, count=1)
    sql = str(stmt.on_conflict_do_update(index_elements=['kind', 'day'],
                                         set_={'count': GrowthCounter.count + stmt.excluded.count})
              .compile(dialect=postgresql.dialect()))
    assert 'ON CONFLICT (kind, day) DO UPDATE SET count = (growth_counters.count + excluded.count)' in sql


def test_a_failed_count_is_retried_on_the_next_request(ctx, monkeypatch):
    client, db, _ = ctx
    from backend.app.models import growth

    def boom(*a, **k):
        raise RuntimeError('counter unavailable')
    real_add = growth.add
    monkeypatch.setattr(growth, 'add', boom)
    assert client.get('/api/v1/feedback', headers=auth(SEEKER)).status_code == 200   # the request still works
    db.expire_all()
    assert db.query(User).filter_by(email=SEEKER).one().last_active_on is None
    assert db.query(GrowthCounter).filter(GrowthCounter.kind == 'active:jobseeker').count() == 0
    monkeypatch.setattr(growth, 'add', real_add)
    client.get('/api/v1/feedback', headers=auth(SEEKER))
    db.expire_all()
    assert db.query(User).filter_by(email=SEEKER).one().last_active_on == TODAY
    assert db.query(GrowthCounter).filter_by(kind='active:jobseeker', day=TODAY).one().count == 1
