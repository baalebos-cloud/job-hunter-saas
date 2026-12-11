"""AI Evaluation & QA: the department and role, guidelines accepted before work,
made-up test data only, test cases and runs, findings and their status flow
(the analyst reports and retests, the founder triages), the AI quality rubric,
screenshots, the monthly summary (counts only) and access rules; the two tracks
(AI Evaluation and Software QA), structured evaluation results, the automatic
regression flag, measured metrics, the six-month trend and the CSV report."""
import secrets
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.database import Base, get_db
from backend.app.dependencies.roles import CONSOLE_PERMISSIONS, DEFAULT_MATRIX
from backend.app.main import app
from backend.app.models.qa import QaFindingEvent
from backend.app.models.registry import import_all_models
from backend.app.models.user import User
from backend.app.services import departments, security_events
from backend.app.services import qa as svc
from backend.app.services.auth_service import create_access_token

OWNER, QA, PM, HEAD = 'owner@example.com', 'qa@example.com', 'pm@example.com', 'head@example.com'
BASE = '/api/v1/console/qa'
CHROME = {'user-agent': 'Mozilla/5.0 (Macintosh) AppleWebKit/605.1.15 Safari/605.1.15'}
PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 64
RESUME = 'Ada Test\nada.test@example.com\nData analyst, Acme Ltd, 2021-2024. SQL, Excel, Power BI.'
JOB = 'Data analyst. Must have SQL and Python. Nice to have Tableau.'


@pytest.fixture
def ctx(monkeypatch):
    import_all_models()
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    staff = dict(hashed_password=secrets.token_urlsafe(), is_verified=True, totp_enabled_at=datetime.utcnow())
    db.add_all([User(email=OWNER, full_name='Olu Owner', role='super_admin', **staff),
                User(email=QA, full_name='Quinn Analyst', role='qa_analyst', **staff),
                User(email=PM, full_name='Pam Product', role='product_manager', **staff),
                User(email=HEAD, full_name='Hana Head', role='head_of_marketing', **staff)])
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    monkeypatch.setattr(security_events, '_session', Session)
    monkeypatch.setattr('backend.app.database.SessionLocal', Session)
    monkeypatch.setattr('backend.app.core.rate_limit.hit', lambda *a, **k: (True, 0))
    audit = []
    monkeypatch.setattr('backend.app.routes.qa.record_event',
                        lambda action, actor=None, details=None, trace_id=None: audit.append((action, details)))
    yield TestClient(app), db, audit
    app.dependency_overrides.clear(); db.close(); engine.dispose()


def auth(email):
    return {'Authorization': 'Bearer ' + create_access_token({'sub': email}), **CHROME}


def ack(client, who=QA):
    r = client.post(f'{BASE}/guidelines/ack', json={'version': svc.GUIDELINES_VERSION}, headers=auth(who))
    assert r.status_code == 200, r.text


def add_case(client, **extra):
    body = {'title': 'Tailoring never adds skills', 'category': 'functional', 'area': 'resume_tailoring',
            'steps': '1. Upload the test resume. 2. Paste the test job. 3. Tailor.', 'input_resume': RESUME,
            'input_job': JOB, 'expected': 'Python and Tableau appear as missing, never as skills.',
            'pass_rule': 'No skill, employer, date or number appears that is not in the test resume.', **extra}
    return client.post(f'{BASE}/cases', json=body, headers=auth(QA))


def report(client, **extra):
    body = {'kind': 'ai_quality', 'title': 'Python added to the skills list', 'area': 'resume_tailoring',
            'severity': 's3', 'rubric': 'invented', 'steps': 'Run TC-1 with the test resume.',
            'expected': 'Python listed as missing.', 'actual': 'Python appears under Skills.', **extra}
    return client.post(f'{BASE}/findings', json=body, headers=auth(QA))


def move(client, finding_id, to, who=OWNER, note=None, **extra):
    return client.post(f'{BASE}/findings/{finding_id}/status', json={'to': to, 'note': note, **extra},
                       headers=auth(who))


def test_department_role_and_permissions():
    assert departments.DEPARTMENTS['quality'] == ('AI Evaluation & QA',
                                                  'Tests the product and checks the quality of AI output')
    assert departments.ROLE_DEPARTMENT['qa_analyst'] == 'quality'
    assert departments.ROLE_LABELS['qa_analyst'] == 'AI evaluation & QA analyst'
    perms = set(DEFAULT_MATRIX['qa_analyst'][1])
    assert perms == {'qa:read', 'qa:manage'}                       # no triage, no other department
    assert {'qa:read', 'qa:manage', 'qa:triage'} <= set(DEFAULT_MATRIX['super_admin'][1])
    assert 'qa:read' in CONSOLE_PERMISSIONS
    for role, (_, granted) in DEFAULT_MATRIX.items():
        if role not in ('super_admin', 'qa_analyst'):
            assert not {p for p in granted if p.startswith('qa:')}, role


def test_access(ctx):
    client, _, _ = ctx
    for who in (QA, OWNER):
        r = client.get(BASE, headers=auth(who))
        assert r.status_code == 200, r.text
        data = r.json()
        assert len(data['guidelines']) == 10 and data['rubric']['invented']['severity'] == 's1'
    assert client.get(BASE, headers=auth(QA)).json()['can_triage'] is False
    assert client.get(BASE, headers=auth(OWNER)).json()['can_triage'] is True
    for who in (PM, HEAD):
        assert client.get(BASE, headers=auth(who)).status_code == 403
    assert client.get(BASE).status_code == 401
    # The analyst cannot reach user accounts, support, finance or legal.
    for path in ('/api/v1/admin/accounts', '/api/v1/console/finance', '/api/v1/console/matters'):
        assert client.get(path, headers=auth(QA)).status_code in (403, 404), path


def test_guidelines_must_be_accepted_first(ctx):
    client, db, audit = ctx
    assert client.get(BASE, headers=auth(QA)).json()['acknowledged'] is False
    assert add_case(client).status_code == 403
    assert report(client).status_code == 403
    assert client.post(f'{BASE}/guidelines/ack', json={'version': 0}, headers=auth(QA)).status_code == 422
    ack(client)
    assert ('qa.guidelines_accepted', {'version': svc.GUIDELINES_VERSION}) in audit
    assert client.get(BASE, headers=auth(QA)).json()['acknowledged'] is True
    assert add_case(client).status_code == 201


def test_test_data_must_be_made_up(ctx):
    client, _, _ = ctx
    ack(client)
    r = add_case(client, input_resume='Jane Real\njane.real@gmail.com\nEngineer')
    assert r.status_code == 422 and 'made up' in r.json()['detail']
    assert add_case(client, input_resume='Jane Test\njane@example.com\nEngineer').status_code == 201
    assert report(client, actual='Sent to someone@company.co.uk').status_code == 422


def test_cases_and_runs(ctx):
    client, _, audit = ctx
    ack(client)
    case = add_case(client).json()['cases'][0]
    assert case['ref'] == f"TC-{case['id']}" and case['last_run'] is None
    runs = f"{BASE}/cases/{case['id']}/runs"
    assert client.post(runs, json={'result': 'fail'}, headers=auth(QA)).status_code == 422   # a fail needs a note
    assert client.post(runs, json={'result': 'maybe'}, headers=auth(QA)).status_code == 422
    assert client.post(runs, json={'result': 'pass'}, headers=auth(QA)).status_code == 201
    r = client.post(runs, json={'result': 'blocked', 'note': 'Upload page down in staging.'}, headers=auth(QA))
    data = r.json()
    assert data['cases'][0]['last_run']['result'] == 'blocked' and len(data['runs']) == 2
    assert data['summary']['runs'] == {'pass': 1, 'fail': 0, 'blocked': 1} and data['summary']['pass_rate'] == 50
    # Retire: no runs on retired cases.
    client.patch(f"{BASE}/cases/{case['id']}", json={'status': 'retired'}, headers=auth(QA))
    assert client.post(runs, json={'result': 'pass'}, headers=auth(QA)).status_code == 409
    assert ('qa.run_logged', {'case_id': case['id'], 'run_id': 1, 'result': 'pass', 'regression': False}) in audit
    assert all('Ada Test' not in str(d) for _, d in audit)          # audit never carries test data


def test_rubric_sets_the_severity(ctx):
    client, _, _ = ctx
    ack(client)
    finding = report(client).json()
    assert finding['severity'] == 's1' and finding['kind'] == 'ai_quality' and finding['status'] == 'new'
    assert report(client, rubric='wording', severity='s1').json()['severity'] == 's4'
    assert report(client, rubric=None, kind='ux', severity='s3').json()['severity'] == 's3'
    assert report(client, rubric='nope').status_code == 422


def test_status_flow(ctx):
    client, db, audit = ctx
    ack(client)
    f = report(client).json()
    fid = f['id']
    # Only the founder triages.
    assert move(client, fid, 'accepted', who=QA).status_code == 403
    assert move(client, fid, 'fixed').status_code == 409                       # must be accepted first
    assert move(client, fid, 'rejected').status_code == 422                    # a rejection needs a reason
    assert move(client, fid, 'accepted', severity='s2').json()['severity'] == 's2'
    assert move(client, fid, 'fixed').json()['status'] == 'fixed'
    # The analyst retests: it failed, so it is reopened with a note.
    assert move(client, fid, 'accepted', who=QA).status_code == 422
    assert move(client, fid, 'accepted', who=QA, note='Still adds Python on the second run.').status_code == 200
    move(client, fid, 'fixed')
    assert move(client, fid, 'verified', who=QA).json()['status'] == 'verified'
    assert move(client, fid, 'closed', who=QA).status_code == 403
    closed = move(client, fid, 'closed').json()
    assert closed['status'] == 'closed'
    assert [h['to'] for h in closed['history'] if h['action'] in ('reported', 'status')] == [
        'new', 'accepted', 'fixed', 'accepted', 'fixed', 'verified', 'closed']
    # Reopen a closed finding with a note.
    assert move(client, fid, 'accepted', who=QA, note='Back after the last release.').json()['status'] == 'accepted'
    assert ('qa.finding_moved', {'finding_id': fid, 'from': 'fixed', 'to': 'verified', 'severity': 's2'}) in audit

    other = report(client, rubric='wording').json()['id']
    r = move(client, other, 'rejected', note='Wording is intentional and matches the resume.')
    assert r.json()['decision_note'] == 'Wording is intentional and matches the resume.'


def test_screenshots(ctx):
    client, _, _ = ctx
    ack(client)
    fid = report(client).json()['id']
    url = f'{BASE}/findings/{fid}/screenshots'
    r = client.post(url, files={'file': ('shot.png', PNG, 'image/png')}, headers=auth(QA))
    assert r.status_code == 201 and r.json()['files'][0]['filename'] == 'shot.png'
    file_id = r.json()['files'][0]['id']
    got = client.get(f'{url}/{file_id}', headers=auth(OWNER))
    assert got.status_code == 200 and got.content == PNG and got.headers['cache-control'] == 'private, no-store'
    assert client.post(url, files={'file': ('x.pdf', b'%PDF-1.4 x', 'application/pdf')},
                       headers=auth(QA)).status_code == 422
    assert client.post(url, files={'file': ('big.png', PNG + b'0' * svc.MAX_SHOT_BYTES, 'image/png')},
                       headers=auth(QA)).status_code == 422
    for _ in range(svc.MAX_SHOTS_PER_FINDING - 1):
        client.post(url, files={'file': ('s.png', PNG, 'image/png')}, headers=auth(QA))
    assert client.post(url, files={'file': ('s.png', PNG, 'image/png')}, headers=auth(QA)).status_code == 422
    assert client.get(f'{url}/{file_id}', headers=auth(PM)).status_code == 403


def test_monthly_summary_is_counts_only(ctx):
    client, _, _ = ctx
    ack(client)
    a = report(client).json()['id']
    report(client, rubric='wording')
    move(client, a, 'accepted')
    month = datetime.utcnow().strftime('%Y-%m')
    s = client.get(f'{BASE}/summary', params={'month': month}, headers=auth(QA)).json()
    assert s['findings_reported'] == {'s1': 1, 's2': 0, 's3': 0, 's4': 1} and s['findings_reported_total'] == 2
    assert s['decisions']['accepted'] == 1 and s['open_by_severity']['s1'] == 1
    assert s['rubric_failures']['invented'] == 1 and s['rubric_failures']['wording'] == 1
    flat = str(s)
    assert 'Python' not in flat and 'Quinn' not in flat                 # counts only
    assert client.get(f'{BASE}/summary', params={'month': '2026-13'}, headers=auth(QA)).status_code == 422


def test_notes_and_history(ctx):
    client, db, _ = ctx
    ack(client)
    fid = report(client).json()['id']
    r = client.post(f'{BASE}/findings/{fid}/notes', json={'note': 'Also happens on mobile.'}, headers=auth(QA))
    assert r.status_code == 200 and r.json()['history'][-1]['note'] == 'Also happens on mobile.'
    assert r.json()['history'][-1]['by'] == 'Quinn Analyst'
    assert db.query(QaFindingEvent).count() == 2


def run(client, case_id, **body):
    return client.post(f'{BASE}/cases/{case_id}/runs', json=body, headers=auth(QA))


def test_tracks_and_focus(ctx):
    client, _, _ = ctx
    data = client.get(BASE, headers=auth(QA)).json()
    assert set(data['tracks']) == {'ai_eval', 'software_qa'}
    ai = {k for k, v in data['categories'].items() if v['track'] == 'ai_eval'}
    assert ai == {'accuracy', 'hallucination', 'consistency', 'prompt', 'output_quality', 'performance'}
    assert {k for k, v in data['categories'].items() if v['track'] == 'software_qa'} == {
        'functional', 'api', 'reliability'}
    ack(client)
    assert add_case(client, category='vibes').status_code == 422
    cases = add_case(client, category='hallucination', regression=True).json()['cases']
    assert cases[0]['track'] == 'ai_eval' and cases[0]['regression'] is True
    edited = client.patch(f"{BASE}/cases/{cases[0]['id']}", json={'category': 'api', 'regression': False},
                          headers=auth(QA)).json()['cases'][0]
    assert edited['track'] == 'software_qa' and edited['regression'] is False
    finding = report(client).json()
    assert finding['track'] == 'ai_eval'
    assert report(client, kind='bug', rubric=None).json()['track'] == 'software_qa'


def test_ai_runs_are_structured(ctx):
    client, _, _ = ctx
    ack(client)
    ai = add_case(client, category='hallucination').json()['cases'][0]['id']
    assert run(client, ai, result='pass').status_code == 422                        # needs a quality score
    assert run(client, ai, result='pass', score=6).status_code == 422
    assert run(client, ai, result='pass', score=4, checks={'nope': 'pass'}).status_code == 422
    r = run(client, ai, result='pass', score=4, checks={'invented': 'fail'})
    assert r.status_code == 422 and 'cannot pass' in r.json()['detail']
    assert run(client, ai, result='pass', score=4, response_seconds=0).status_code == 422
    assert run(client, ai, result='blocked', note='Timed out.', score=3).status_code == 422
    r = run(client, ai, result='pass', score=5, response_seconds=12.345, build='2026-12-11',
            checks={'invented': 'pass', 'changed_facts': 'pass'})
    assert r.status_code == 201, r.text
    got = r.json()['runs'][0]
    assert (got['score'], got['response_seconds'], got['build']) == (5, 12.35, '2026-12-11')
    assert got['checks'] == {'invented': 'pass', 'changed_facts': 'pass'} and got['track'] == 'ai_eval'
    qa = add_case(client).json()['cases']
    qa_id = next(c['id'] for c in qa if c['track'] == 'software_qa')
    assert run(client, qa_id, result='pass', score=5).status_code == 422             # scores are AI-only
    assert run(client, qa_id, result='pass', build='v1.4', response_seconds=0.8).status_code == 201


def test_regression_flag(ctx):
    client, _, audit = ctx
    ack(client)
    cid = add_case(client).json()['cases'][0]['id']
    assert run(client, cid, result='fail', note='Broken from the start.').json()['runs'][0]['is_regression'] is False
    run(client, cid, result='pass')
    run(client, cid, result='blocked', note='Staging down.')                        # blocked runs are skipped
    r = run(client, cid, result='fail', note='Export broke after the release.')
    assert r.json()['runs'][0]['is_regression'] is True
    assert r.json()['metrics']['software_qa']['regressions'] == 1
    assert run(client, cid, result='fail', note='Still broken.').json()['runs'][0]['is_regression'] is False
    assert audit[-1][1]['regression'] is False


def test_metrics_trend_and_report(ctx):
    client, _, audit = ctx
    ack(client)
    ai = add_case(client, category='hallucination').json()['cases'][0]['id']
    run(client, ai, result='pass', score=5, response_seconds=10, checks={'invented': 'pass', 'changed_facts': 'pass'})
    run(client, ai, result='fail', note='Added Python.', score=2, response_seconds=20,
        checks={'invented': 'fail', 'wording': 'pass'})
    qa = add_case(client, regression=True).json()['cases']
    qa_id = next(c['id'] for c in qa if c['track'] == 'software_qa')
    run(client, qa_id, result='pass')
    run(client, qa_id, result='fail', note='The DOCX download returns an error.')
    fid = report(client).json()['id']
    move(client, fid, 'accepted')
    move(client, fid, 'fixed')
    move(client, fid, 'accepted', who=QA, note='Still adds Python.')

    month = datetime.utcnow().strftime('%Y-%m')
    r = client.get(f'{BASE}/metrics', params={'month': month}, headers=auth(OWNER))
    assert r.status_code == 200, r.text
    m, trend = r.json()['metrics'], r.json()['trend']
    a, q = m['ai_eval'], m['software_qa']
    assert (a['runs'], a['pass_rate'], a['avg_score']) == (2, 50.0, 3.5)
    assert (a['hallucination_rate'], a['hallucinations'], a['hallucination_runs']) == (50.0, 1, 2)
    assert (a['consistency'], a['consistency_cases']) == (0.0, 1)                    # pass then fail: inconsistent
    assert (a['avg_response_seconds'], a['max_response_seconds']) == (15.0, 20.0)
    assert a['checks']['invented'] == {'recorded': 2, 'failed': 1, 'fail_rate': 50.0}
    assert a['regressions'] == 1 and a['by_category']['hallucination']['runs'] == 2
    assert (a['findings_reported'], a['fixed'], a['reopened'], a['reopen_rate']) == (1, 1, 1, 100.0)
    assert a['median_days_to_fix'] == 0.0
    assert (q['runs'], q['pass_rate'], q['regressions'], q['findings_reported']) == (2, 50.0, 1, 0)
    assert m['regression_suite'] == {'cases': 1, 'run_this_month': 1, 'passing': 0}
    assert len(trend) == 6 and trend[-1]['month'] == month and trend[-1]['regressions'] == 2
    assert trend[0]['ai_runs'] == 0 and trend[0]['ai_pass_rate'] is None              # no data is never a zero

    csv = client.get(f'{BASE}/report.csv', params={'month': month}, headers=auth(QA))
    assert csv.status_code == 200 and csv.headers['content-type'].startswith('text/csv')
    assert csv.headers['content-disposition'] == f'attachment; filename="baalebos-qa-report-{month}.csv"'
    lines = csv.text.splitlines()
    assert lines[0] == 'month,track,metric,value'
    assert f'{month},AI Evaluation,hallucination_rate,50.0' in lines
    assert f'{month},Software QA,regressions,1' in lines
    for secret in ('Python', 'Quinn', 'Ada', 'DOCX', 'example.com'):
        assert secret not in csv.text                                              # counts and rates only
    assert ('qa.report_downloaded', {'month': month}) in audit
    assert client.get(f'{BASE}/report.csv', params={'month': month}, headers=auth(PM)).status_code == 403
    assert client.get(f'{BASE}/metrics', params={'month': '2026-1'}, headers=auth(QA)).status_code == 422
