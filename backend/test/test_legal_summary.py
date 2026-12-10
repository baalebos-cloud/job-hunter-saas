"""Legal monthly summary (totals only, CSV) and audit coverage: every route that
changes legal data must write an audit event."""
import inspect
import secrets
from datetime import date, datetime, timedelta

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.database import Base, get_db
from backend.app.main import app
from backend.app.models.audit import AuditLog
from backend.app.models.compliance import ComplianceItem, FeatureSignoff
from backend.app.models.legal import LegalDocumentVersion
from backend.app.models.legal_matter import LegalMatter, LegalMatterEvent
from backend.app.models.privacy_request import PrivacyRequest
from backend.app.models.registry import import_all_models
from backend.app.models.user import User
from backend.app.services import legal_summary as svc
from backend.app.services import privacy_requests, security_events
from backend.app.services.auth_service import create_access_token

GC, VIEWER, PM = 'gc@example.com', 'viewer@example.com', 'pm@example.com'
BASE = '/api/v1/console/legal-summary'

LEGAL_PREFIXES = ('/api/v1/legal', '/api/v1/console/legal', '/api/v1/console/compliance', '/api/v1/privacy',
                  '/api/v1/console/privacy', '/api/v1/console/matters')
AUDIT_MARKERS = ('record_event(', '_audit(', '_act(', 'erase_and_revoke(')
# Routes that change data but are not legal staff actions (documented in the summary tab).
NOT_LEGAL_ACTIONS = {('POST', '/api/v1/legal/notices/{version_id}/dismiss')}


def _api_routes(routes, prefix=''):
    """(full path, route) for every API route, including those inside included routers."""
    for route in routes:
        if isinstance(route, APIRoute):
            yield prefix + route.path, route
        elif hasattr(route, 'original_router'):     # FastAPI's lazily included router
            yield from _api_routes(route.original_router.routes, prefix + route.include_context.prefix)


def test_every_route_that_changes_legal_data_writes_an_audit_event():
    missing, checked = [], 0
    for path, route in _api_routes(app.routes):
        if not path.startswith(LEGAL_PREFIXES):
            continue
        for method in route.methods & {'POST', 'PUT', 'PATCH', 'DELETE'}:
            if (method, path) in NOT_LEGAL_ACTIONS:
                continue
            checked += 1
            if not any(m in inspect.getsource(route.endpoint) for m in AUDIT_MARKERS):
                missing.append(f'{method} {path}')
    assert checked >= 29   # every legal write route at the time of writing
    assert missing == [], f'Legal routes without an audit event: {missing}'


def test_automatic_deletion_of_privacy_requests_is_audited(monkeypatch):
    import_all_models()
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    old = datetime.utcnow() - timedelta(days=40)
    db.add(PrivacyRequest(kind='access', source='public', status='awaiting_verification', received_at=old))
    db.commit()
    events = []
    monkeypatch.setattr('backend.app.services.audit.record_event',
                        lambda action, actor=None, details=None, trace_id=None: events.append((action, details)))
    assert privacy_requests.purge(db)['unverified'] == 1
    assert events == [('privacy.requests_purged', {'closed': 0, 'unverified': 1})]
    assert privacy_requests.purge(db)['unverified'] == 0 and len(events) == 1   # nothing deleted, nothing logged
    db.close(); engine.dispose()


@pytest.fixture
def ctx(monkeypatch):
    import_all_models()
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    staff = dict(hashed_password=secrets.token_urlsafe(), is_verified=True, totp_enabled_at=datetime.utcnow())
    db.add_all([User(email=GC, full_name='Grace Head', role='general_counsel', **staff),
                User(email=VIEWER, full_name='Val Viewer', role='legal_viewer', **staff),
                User(email=PM, full_name='Pam Product', role='product_manager', **staff)])
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    monkeypatch.setattr(security_events, '_session', Session)
    monkeypatch.setattr('backend.app.database.SessionLocal', Session)
    yield TestClient(app), db
    app.dependency_overrides.clear(); db.close(); engine.dispose()


def auth(email):
    return {'Authorization': 'Bearer ' + create_access_token({'sub': email})}


def seed(db):
    """November 2026, with a little noise in October and December."""
    nov = lambda d, h=12: datetime(2026, 11, d, h)  # noqa: E731
    db.add_all([
        LegalDocumentVersion(slug='privacy', version=3, status='published', title='Privacy', body='x', material=True,
                             published_at=nov(3), approved_at=nov(2), updated_at=nov(3)),
        LegalDocumentVersion(slug='terms', version=2, status='published', title='Terms', body='x',
                             published_at=datetime(2026, 10, 30), approved_at=datetime(2026, 10, 29),
                             updated_at=datetime(2026, 10, 30)),
        LegalDocumentVersion(slug='cookies', status='in_review', title='Cookies', body='x', updated_at=nov(20)),
        # Privacy: closed on time, closed late, refused, still open and overdue at month end, extended.
        PrivacyRequest(kind='access', source='profile', status='completed', received_at=nov(1), verified_at=nov(1),
                       due_on=date(2026, 12, 1), closed_at=nov(10)),
        PrivacyRequest(kind='erasure', source='public', status='completed', received_at=datetime(2026, 9, 20),
                       verified_at=datetime(2026, 9, 20), due_on=date(2026, 10, 20), closed_at=nov(2)),
        PrivacyRequest(kind='objection', source='staff', status='refused', received_at=nov(5), verified_at=nov(5),
                       due_on=date(2026, 12, 5), closed_at=nov(6)),
        PrivacyRequest(kind='access', source='public', status='in_progress', received_at=datetime(2026, 10, 1),
                       verified_at=datetime(2026, 10, 1), due_on=date(2026, 11, 20), extended_at=nov(15)),
        ComplianceItem(title='GDPR Art. 12', status='at_risk', features=[], evidence=[],
                       review_date=date.today() - timedelta(days=1)),
        ComplianceItem(title='Cookie consent', status='compliant', features=[], evidence=[]),
        FeatureSignoff(feature='ai_screening', decision='approved', item_ids=[], decided_at=nov(8)),
        FeatureSignoff(feature='ai_screening', decision='withdrawn', item_ids=[], decided_at=datetime(2026, 12, 1)),
    ])
    a = LegalMatter(kind='takedown', title='T', priority='urgent', status='closed', created_at=nov(4), closed_at=nov(9))
    b = LegalMatter(kind='dispute', title='D', priority='high', status='in_progress', legal_hold=True, created_at=nov(5))
    c = LegalMatter(kind='contract_review', title='C', priority='normal', status='in_progress',
                    created_at=datetime(2026, 10, 2))
    db.add_all([a, b, c]); db.flush()
    db.add_all([LegalMatterEvent(matter_id=a.id, action='opened', at=nov(4)),
                LegalMatterEvent(matter_id=a.id, action='file_downloaded', at=nov(6)),
                LegalMatterEvent(matter_id=a.id, action='closed', at=nov(9)),
                LegalMatterEvent(matter_id=b.id, action='opened', at=nov(5)),
                LegalMatterEvent(matter_id=b.id, action='hold_placed', at=nov(7)),
                LegalMatterEvent(matter_id=c.id, action='opened', at=datetime(2026, 10, 2)),
                LegalMatterEvent(matter_id=c.id, action='closed', at=datetime(2026, 10, 20)),
                LegalMatterEvent(matter_id=c.id, action='reopened', at=datetime(2026, 12, 2))])
    for action, ts, details in [('legal.sent_back', nov(1), {'document': 'privacy'}),
                                ('legal.published', nov(3), {'document': 'privacy'}),
                                ('privacy.requests_purged', nov(12), {'closed': 0, 'unverified': 2}),
                                ('legal.matter_opened', nov(4), {'ref': 'LM-0001'}),
                                ('feature_signoff.approved', nov(8), {}),
                                ('legal.published', datetime(2026, 12, 2), {'document': 'terms'})]:
        db.add(AuditLog(ts=ts, trace_id=secrets.token_hex(8), kind='event', action=action, details=details))
    db.commit()


def test_november_totals(ctx):
    client, db = ctx
    seed(db)
    r = client.get(BASE, params={'month': '2026-11'}, headers=auth(GC))
    assert r.status_code == 200, r.text
    s = r.json()
    assert s['month_label'] == 'November 2026'
    assert s['documents'] == {'published': 1, 'published_material': 1, 'approved': 1, 'sent_back': 1, 'in_review_now': 1}
    p = s['privacy']
    assert (p['received'], p['closed'], p['closed_on_time'], p['closed_late'], p['refused']) == (2, 3, 2, 1, 1)
    assert p['received_by_kind'] == {'access': 1, 'erasure': 0, 'rectification': 0, 'objection': 1}
    assert (p['extended'], p['open_overdue_at_month_end'], p['unconfirmed_expired']) == (1, 1, 2)
    m = s['matters']
    assert (m['opened'], m['closed'], m['open_at_month_end'], m['on_hold_at_month_end'], m['files_downloaded']) == (2, 1, 1, 1, 1)
    assert m['opened_by_kind']['takedown'] == 1 and m['opened_by_kind']['dispute'] == 1
    c = s['compliance']
    assert c['items_now'] == 2 and c['by_status_now']['at_risk'] == 1 and c['reviews_past_date_now'] == 1
    assert c['signoffs'] == {'approved': 1, 'rejected': 0, 'withdrawn': 0}
    coverage = {row['area']: row['events'] for row in s['audit_coverage']}
    assert coverage == {'Legal documents': 2, 'Compliance': 1, 'Privacy requests': 1, 'Legal matters': 1}
    assert '2026-11' in r.json()['months']
    # Totals only: nothing personal or descriptive leaves the endpoint.
    for text in ('Grace', '@', '"T"', 'LM-0001'):
        assert text not in r.text


def test_october_month_end_state_ignores_later_reopen(ctx):
    client, db = ctx
    seed(db)
    m = client.get(BASE, params={'month': '2026-10'}, headers=auth(GC)).json()['matters']
    assert (m['opened'], m['closed'], m['open_at_month_end']) == (1, 1, 0)


def test_csv_and_permissions(ctx):
    client, db = ctx
    seed(db)
    r = client.get(f'{BASE}.csv', params={'month': '2026-11'}, headers=auth(VIEWER))
    assert r.status_code == 200 and r.headers['content-type'].startswith('text/csv')
    assert 'legal-summary-2026-11.csv' in r.headers['content-disposition']
    lines = r.text.splitlines()
    assert lines[0] == 'section,measure,2026-11'
    assert 'Privacy requests,Closed on time,2' in lines and 'Legal documents,Published,1' in lines
    assert client.get(BASE, headers=auth(PM)).status_code == 403
    assert client.get(BASE, params={'month': 'nope'}, headers=auth(GC)).status_code == 422
    assert client.get(BASE, params={'month': '2999-01'}, headers=auth(GC)).status_code == 422


def test_deleting_a_closed_matter_keeps_past_months_totals(ctx, monkeypatch):
    client, db = ctx
    seed(db)
    before = {m: client.get(BASE, params={'month': m}, headers=auth(GC)).json()['matters'] for m in ('2026-10', '2026-11')}

    def write_now(action, actor=None, details=None, trace_id=None):   # the audit writer, synchronously
        db.add(AuditLog(ts=datetime.utcnow(), trace_id=secrets.token_hex(8), kind='event', action=action,
                        details=details))
        db.commit()
    monkeypatch.setattr('backend.app.routes.legal_matters.record_event', write_now)
    closed = db.query(LegalMatter).filter_by(kind='takedown').one()
    r = client.delete(f'/api/v1/console/matters/{closed.id}', headers=auth(GC))
    assert r.status_code == 200, r.text
    assert db.query(LegalMatter).filter_by(kind='takedown').count() == 0
    after = {m: client.get(BASE, params={'month': m}, headers=auth(GC)).json()['matters'] for m in ('2026-10', '2026-11')}
    assert after == before
    # The deletion record keeps action names and times only: no title, other side or notes.
    details = db.query(AuditLog).filter_by(action='legal.matter_deleted').one().details
    assert set(details['lifecycle']) == {'opened_at', 'kind', 'events'}
    assert {a for a, _ in details['lifecycle']['events']} == {'opened', 'file_downloaded', 'closed'}
