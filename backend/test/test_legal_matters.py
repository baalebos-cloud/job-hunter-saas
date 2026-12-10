"""Legal matters: who can see and change them, Legal-only assignees, append-only
history, closing with an outcome, legal holds, file checks and logged downloads,
deletion rules and erasure of a staff member."""
import io
import secrets
import zipfile
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.database import Base, get_db
from backend.app.main import app
from backend.app.models.legal_matter import LegalMatter, LegalMatterEvent, LegalMatterFile
from backend.app.models.registry import import_all_models
from backend.app.models.user import User
from backend.app.services import legal_matters as svc
from backend.app.services import security_events
from backend.app.services.auth_service import create_access_token

GC, COUNSEL, PRIVACY, COMPLIANCE, VIEWER, PM, OWNER = (
    'gc@example.com', 'counsel@example.com', 'privacy@example.com', 'compliance@example.com',
    'viewer@example.com', 'pm@example.com', 'owner@example.com')
BASE = '/api/v1/console/matters'
PDF = b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF'
PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 32


def docx_bytes():
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        z.writestr('[Content_Types].xml', '<Types/>')
        z.writestr('word/document.xml', '<w:document/>')
    return out.getvalue()


@pytest.fixture
def ctx(monkeypatch):
    import_all_models()
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    staff = dict(hashed_password=secrets.token_urlsafe(), is_verified=True, totp_enabled_at=datetime.utcnow())
    db.add_all([User(email=GC, full_name='Grace Head', role='general_counsel', **staff),
                User(email=COUNSEL, full_name='Lee Counsel', role='legal_counsel', **staff),
                User(email=PRIVACY, full_name='Pat Privacy', role='privacy_officer', **staff),
                User(email=COMPLIANCE, full_name='Cal Compliance', role='compliance_officer', **staff),
                User(email=VIEWER, full_name='Val Viewer', role='legal_viewer', **staff),
                User(email=PM, full_name='Pam Product', role='product_manager', **staff),
                User(email=OWNER, full_name='Olu Owner', role='super_admin', **staff)])
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    monkeypatch.setattr(security_events, '_session', Session)
    monkeypatch.setattr('backend.app.database.SessionLocal', Session)
    monkeypatch.setattr('backend.app.core.rate_limit.hit', lambda *a, **k: (True, 0))
    audit = []
    monkeypatch.setattr('backend.app.routes.legal_matters.record_event',
                        lambda action, actor=None, details=None, trace_id=None: audit.append((action, details)))
    yield TestClient(app), db, audit
    app.dependency_overrides.clear(); db.close(); engine.dispose()


def auth(email):
    return {'Authorization': 'Bearer ' + create_access_token({'sub': email})}


def uid(db, email):
    return db.query(User).filter_by(email=email).one().id


def open_matter(client, who=COUNSEL, **extra):
    body = {'kind': 'takedown', 'title': 'Employer reports a copied job listing',
            'counterparty': 'Example Hiring Co', 'priority': 'urgent', **extra}
    r = client.post(BASE, json=body, headers=auth(who))
    assert r.status_code == 201, r.text
    return r.json()


def test_who_can_read_and_change_matters(ctx):
    client, _, _ = ctx
    for who in (GC, COUNSEL, PRIVACY, COMPLIANCE, OWNER):
        assert client.get(BASE, headers=auth(who)).status_code == 200, who
    for who in (VIEWER, PM):
        assert client.get(BASE, headers=auth(who)).status_code == 403, who
    body = {'kind': 'dispute', 'title': 'x'}
    for who in (PRIVACY, COMPLIANCE, VIEWER):
        assert client.post(BASE, json=body, headers=auth(who)).status_code == 403, who
    matter = open_matter(client)
    assert client.post(f"{BASE}/{matter['id']}/hold", json={'on': True, 'reason': 'r'},
                       headers=auth(COUNSEL)).status_code == 403


def test_open_update_note_close_reopen_with_append_only_history(ctx):
    client, db, audit = ctx
    matter = open_matter(client, note='Employer says the listing copies their wording.',
                         due_on=(date.today() + timedelta(days=2)).isoformat())
    assert matter['ref'] == f"LM-{matter['id']:04d}" and matter['status'] == 'open'
    mid = matter['id']
    r = client.patch(f'{BASE}/{mid}', json={'status': 'in_progress', 'assignee_id': uid(db, COUNSEL)},
                     headers=auth(COUNSEL))
    assert r.status_code == 200 and r.json()['assignee'] == 'Lee Counsel'
    assert client.patch(f'{BASE}/{mid}', json={'status': 'closed'}, headers=auth(COUNSEL)).status_code == 422
    assert client.post(f'{BASE}/{mid}/notes', json={'text': 'Listing hidden while we review.'},
                       headers=auth(COUNSEL)).status_code == 200
    assert client.post(f'{BASE}/{mid}/close', json={'text': '  '}, headers=auth(COUNSEL)).status_code == 422
    r = client.post(f'{BASE}/{mid}/close', json={'text': 'Listing removed; employer informed.'}, headers=auth(COUNSEL))
    assert r.json()['status'] == 'closed' and r.json()['outcome_note'] == 'Listing removed; employer informed.'
    assert client.patch(f'{BASE}/{mid}', json={'priority': 'low'}, headers=auth(COUNSEL)).status_code == 409
    r = client.post(f'{BASE}/{mid}/reopen', json={'text': 'Employer replied'}, headers=auth(COUNSEL))
    assert r.json()['status'] == 'in_progress'
    actions = [e['action'] for e in r.json()['events']]
    assert actions == ['opened', 'updated', 'note', 'closed', 'reopened']
    assert r.json()['events'][1]['note'] == 'Status: Open → In progress; Assigned to Lee Counsel.'
    # No endpoint edits or deletes history.
    assert client.delete(f'{BASE}/{mid}/events/1', headers=auth(GC)).status_code in (404, 405)
    assert [a for a, _ in audit] == ['legal.matter_opened', 'legal.matter_updated', 'legal.matter_note_added',
                                     'legal.matter_closed', 'legal.matter_reopened']
    assert all('Example' not in str(d) for _, d in audit)  # only reference and type go to the audit log


def test_only_legal_department_can_be_assigned(ctx):
    client, db, _ = ctx
    mid = open_matter(client)['id']
    for who in (PM, VIEWER):  # outside Legal, or in Legal without matters:read
        r = client.patch(f'{BASE}/{mid}', json={'assignee_id': uid(db, who)}, headers=auth(COUNSEL))
        assert r.status_code == 422, who
    names = {a['name'] for a in client.get(BASE, headers=auth(GC)).json()['assignees']}
    assert names == {'Grace Head', 'Lee Counsel', 'Pat Privacy', 'Cal Compliance'}


def test_summary_counts(ctx):
    client, _, _ = ctx
    open_matter(client, due_on=(date.today() + timedelta(days=3)).isoformat())
    open_matter(client, priority='low', due_on=(date.today() - timedelta(days=1)).isoformat())
    waiting = open_matter(client, kind='contract_review', priority='normal')
    client.patch(f"{BASE}/{waiting['id']}", json={'status': 'waiting'}, headers=auth(COUNSEL))
    done = open_matter(client, kind='other', priority='low')
    client.post(f"{BASE}/{done['id']}/close", json={'text': 'Done'}, headers=auth(COUNSEL))
    summary = client.get(BASE, headers=auth(GC)).json()['summary']
    assert summary == {'open': 3, 'urgent_or_high': 1, 'due_7_days': 1, 'overdue': 1, 'waiting': 1,
                       'closed_90_days': 1}


def test_files_are_checked_stored_and_every_download_logged(ctx):
    client, db, audit = ctx
    mid = open_matter(client)['id']
    up = lambda name, raw, who=COUNSEL: client.post(f'{BASE}/{mid}/files', files={'file': (name, raw)},
                                                     headers=auth(who))
    assert up('evil.pdf', b'MZ\x90\x00 not a pdf').status_code == 422
    assert up('big.pdf', PDF + b'0' * svc.MAX_FILE_BYTES).status_code == 422
    assert up('a.pdf', PDF, who=COMPLIANCE).status_code == 403
    r = up('../../employer complaint.pdf', PDF)
    assert r.status_code == 201
    assert up('shot.png', PNG).status_code == 201
    r = up('contract.docx', docx_bytes())
    files = r.json()['files']
    assert [f['filename'] for f in files] == ['employer complaint.pdf', 'shot.png', 'contract.docx']
    assert files[2]['content_type'].endswith('wordprocessingml.document')
    fid = files[0]['id']
    r = client.get(f'{BASE}/{mid}/files/{fid}', headers=auth(COMPLIANCE))  # read-only roles may download
    assert r.status_code == 200 and r.content == PDF
    assert r.headers['content-type'] == 'application/pdf' and 'attachment' in r.headers['content-disposition']
    assert r.headers['cache-control'] == 'private, no-store'
    detail = client.get(f'{BASE}/{mid}', headers=auth(GC)).json()
    assert detail['files'][0]['download_count'] == 1
    assert detail['events'][-1] == {**detail['events'][-1], 'action': 'file_downloaded', 'by': 'Cal Compliance',
                                    'note': 'employer complaint.pdf'}
    assert ('legal.matter_file_downloaded', {'ref': f'LM-{mid:04d}', 'kind': 'takedown',
                                             'file': 'employer complaint.pdf'}) in audit
    # Tampered bytes fail the checksum instead of being served.
    row = db.get(LegalMatterFile, fid)
    row.content = PDF + b'x'
    db.commit()
    assert client.get(f'{BASE}/{mid}/files/{fid}', headers=auth(GC)).status_code == 500
    assert client.get(f'{BASE}/{mid}/files/{fid}', headers=auth(VIEWER)).status_code == 403
    other = open_matter(client)['id']
    assert client.get(f'{BASE}/{other}/files/{fid}', headers=auth(GC)).status_code == 404


def test_hold_blocks_deletion_and_only_closed_matters_can_be_deleted(ctx):
    client, db, audit = ctx
    mid = open_matter(client, kind='dispute')['id']
    client.post(f'{BASE}/{mid}/files', files={'file': ('a.pdf', PDF)}, headers=auth(COUNSEL))
    assert client.delete(f'{BASE}/{mid}', headers=auth(GC)).status_code == 409          # still open
    assert client.post(f'{BASE}/{mid}/hold', json={'on': True, 'reason': 'Chargeback dispute'},
                       headers=auth(GC)).json()['legal_hold'] is True
    client.post(f'{BASE}/{mid}/close', json={'text': 'Won'}, headers=auth(COUNSEL))
    assert client.delete(f'{BASE}/{mid}', headers=auth(COUNSEL)).status_code == 403
    assert client.delete(f'{BASE}/{mid}', headers=auth(GC)).status_code == 409          # on hold
    assert client.post(f'{BASE}/{mid}/hold', json={'on': False, 'reason': 'Dispute closed by the issuer'},
                       headers=auth(GC)).status_code == 200
    r = client.delete(f'{BASE}/{mid}', headers=auth(GC))
    assert r.status_code == 200 and r.json() == {'deleted': f'LM-{mid:04d}'}
    assert db.query(LegalMatter).count() == 0 and db.query(LegalMatterFile).count() == 0
    assert db.query(LegalMatterEvent).count() == 0
    deleted = next(d for a, d in audit if a == 'legal.matter_deleted')
    assert {k: deleted[k] for k in ('ref', 'kind', 'files_deleted')} == {'ref': f'LM-{mid:04d}', 'kind': 'dispute',
                                                                         'files_deleted': 1}
    # Kept for the monthly summary: action names and times only.
    assert {a for a, _ in deleted['lifecycle']['events']} <= {'opened', 'closed', 'reopened', 'hold_placed',
                                                                'hold_lifted', 'file_downloaded'}
    assert 'Chargeback' not in str(deleted)


def test_erasing_a_staff_member_keeps_the_matter(ctx):
    client, db, _ = ctx
    mid = open_matter(client, assignee_id=uid(db, COUNSEL))['id']
    client.post(f'{BASE}/{mid}/files', files={'file': ('a.pdf', PDF)}, headers=auth(COUNSEL))
    from backend.app.services.privacy import erase_user
    erase_user(db, db.query(User).filter_by(email=COUNSEL).one(), requested_by='test')
    db.expire_all()
    matter = db.get(LegalMatter, mid)
    assert matter.assignee_id is None and matter.created_by is None
    assert db.query(LegalMatterFile).one().uploaded_by is None
    assert all(e.user_id is None for e in db.query(LegalMatterEvent))
    detail = client.get(f'{BASE}/{mid}', headers=auth(GC)).json()
    assert detail['assignee'] is None and len(detail['files']) == 1
