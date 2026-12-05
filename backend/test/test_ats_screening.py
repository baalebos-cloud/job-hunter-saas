"""ATS screening and pipeline: must-have answers the employer marks per job, the
automatic decline that only happens when the employer switched it on (with a 24-hour
undo before any email), stage moves, bulk actions and rejection email templates.

No score ever declines anyone."""
from datetime import datetime, timedelta

import pytest

from backend.app.models.application import Application
from backend.app.models.resume import Resume
from backend.app.services import screening
from backend.app.services.application_form import normalize_form
from backend.app.services.job_automation import run_tick
from backend.test.test_application_forms import DETAILS, FORM, HR, good_answers, ids, post_job
from backend.test.test_platform_quality import db, client, headers  # noqa: F401

KNOCKOUT_FORM = {**FORM, 'knockouts': {'std_work_authorization': {'equals': 'yes'},
                                       'std_experience_years': {'min': 3}},
                 'questions': [{**FORM['questions'][0], 'knockout': {'equals': 'yes'}}, *FORM['questions'][1:]]}


@pytest.fixture
def mail(monkeypatch):
    sent = []
    def deliver(to, subject, body, **k):
        if not subject.startswith('Application sent'):       # the usual apply confirmation is not a decline
            sent.append((to, subject, body))
        return True
    monkeypatch.setattr('backend.app.services.support._deliver', deliver)
    return sent


def apply(client, db, job_id, **override):
    db.add(Resume(owner_id=2, filename='optimized_mine.pdf', content=b'%PDF', analysis_data={
        'job_id': job_id, 'overall_score': 72,
        'requirements': [{'requirement': 'Kubernetes', 'priority': 'required', 'matched': True, 'match': 'exact',
                          'evidence': 'private resume text'},
                         {'requirement': 'Go', 'priority': 'preferred', 'matched': False}]}))
    db.commit()
    q = ids(client, job_id)
    answers = {**good_answers(q), q['Have you run Kubernetes in production?']: 'yes', **override}
    return client.post(f'/api/v1/jobs/{job_id}/apply', headers=headers(), json={
        'resume_id': 'mine', 'details': DETAILS, 'answers': answers, 'consent': True})


def hr_list(client, job_id):
    return client.get(f'/api/v1/hr/jobs/{job_id}/applications', headers=headers(HR)).json()


# ── Rules ───────────────────────────────────────────────────────────────────

def test_only_required_yes_no_choice_and_number_questions_can_be_must_haves():
    form = normalize_form(KNOCKOUT_FORM)
    assert form['knockouts']['std_experience_years'] == {'min': 3} and len(form['knockouts']) == 3
    assert form['auto_decline'] is False
    bad = [
        {**FORM, 'knockouts': {'std_cover_letter': {'equals': 'yes'}}},                       # not a yes/no field
        {**FORM, 'questions': [{**FORM['questions'][2], 'knockout': {'in': ['PagerDuty']}}]},  # multi-choice
        {**FORM, 'questions': [{**FORM['questions'][0], 'required': False, 'knockout': {'equals': 'yes'}}]},
        {**FORM, 'questions': [{**FORM['questions'][1], 'knockout': {'in': ['AWS', 'GCP', 'Azure']}}]},  # all options
        {**FORM, 'knockouts': {'std_experience_years': {'min': 99}}},
        {**FORM, 'knockouts': {'q_doesnotexist': {'equals': 'yes'}}},
    ]
    for raw in bad:
        with pytest.raises(ValueError):
            normalize_form(raw)
    # Auto-decline stays off when there is nothing to check.
    assert normalize_form({**FORM, 'auto_decline': True})['auto_decline'] is False


def test_evaluate_compares_only_the_candidates_own_answers():
    form = normalize_form(KNOCKOUT_FORM)
    snapshot = [{'id': 'std_work_authorization', 'label': 'Authorised?', 'value': 'no'},
                {'id': 'std_experience_years', 'label': 'Years', 'value': 5}]
    result = screening.evaluate(form, snapshot)
    assert result['passed'] is False and [f['id'] for f in result['failed']] == ['std_work_authorization', next(
        k for k in form['knockouts'] if k.startswith('q_'))]   # a missing answer counts as missed


# ── Apply time ──────────────────────────────────────────────────────────────

def test_missed_must_have_is_flagged_but_not_declined_unless_the_employer_chose_so(client, db, mail):
    job_id = post_job(client, form=KNOCKOUT_FORM).json()['job_id']
    res = apply(client, db, job_id, std_experience_years='1')
    assert res.status_code == 200 and res.json()['status'] == 'submitted_internal'
    seen = hr_list(client, job_id)[0]
    assert seen['status'] == 'submitted_internal' and seen['screening']['passed'] is False
    assert [f['label'] for f in seen['screening']['failed']] == ['Years of relevant experience']
    assert seen['requirements'] == [{'requirement': 'Kubernetes', 'priority': 'required', 'matched': True, 'match': 'exact'},
                                    {'requirement': 'Go', 'priority': 'preferred', 'matched': False, 'match': None}]
    assert 'private resume text' not in str(seen)


def test_auto_decline_waits_24_hours_hides_from_the_candidate_and_can_be_undone(client, db, mail):
    job_id = post_job(client, form={**KNOCKOUT_FORM, 'auto_decline': True}).json()['job_id']
    res = apply(client, db, job_id, std_work_authorization='no')
    assert res.json()['status'] == 'submitted_internal'                 # the candidate is not told yet
    app = db.query(Application).one()
    assert app.status == 'rejected' and app.decline_reason == 'knockout'
    assert client.get('/api/v1/dashboard/applied', headers=headers()).json()[0]['status'] == 'submitted_internal'
    seen = hr_list(client, job_id)[0]
    assert seen['can_undo'] and seen['decline_email_due_at'] is not None

    assert run_tick(db)['decline_emails_sent'] == 0 and not mail       # not due yet
    undone = client.post(f'/api/v1/hr/applications/{app.id}/undo-decline', headers=headers(HR)).json()
    assert undone['email_stopped'] is True and undone['status'] == 'submitted_internal'
    db.refresh(app)
    assert app.decline_email is None and [e['action'] for e in app.decision_log] == ['applied', 'declined', 'decline_undone']
    assert run_tick(db, datetime.utcnow() + timedelta(days=2))['decline_emails_sent'] == 0 and not mail


def test_the_decline_email_goes_out_after_the_window(client, db, mail):
    job_id = post_job(client, form={**KNOCKOUT_FORM, 'auto_decline': True}).json()['job_id']
    apply(client, db, job_id, std_work_authorization='no')
    later = datetime.utcnow() + timedelta(hours=25)
    assert run_tick(db, later)['decline_emails_sent'] == 1
    to, subject, body = mail[0]
    assert to == 'candidate@example.com' and subject == 'Your application for Senior DevOps Engineer at Northwind'
    assert 'Hi Ada' in body
    assert run_tick(db, later)['decline_emails_sent'] == 0              # sent once
    assert client.get('/api/v1/dashboard/applied', headers=headers()).json()[0]['status'] == 'rejected'
    res = client.post(f'/api/v1/hr/applications/{db.query(Application).one().id}/undo-decline', headers=headers(HR))
    assert res.json()['email_stopped'] is False                          # restored, but the email had gone


# ── Pipeline actions ────────────────────────────────────────────────────────

def test_moving_between_stages_sets_the_status_and_revives_a_declined_application(client, db, mail):
    job_id = post_job(client).json()['job_id']
    apply(client, db, job_id)
    app = db.query(Application).one()
    plan = client.get(f'/api/v1/hr/jobs/{job_id}/plan', headers=headers(HR)).json()['stages']
    interview = next(s for s in plan if s['kind'] == 'interview')
    res = client.patch(f'/api/v1/hr/applications/{app.id}/stage', headers=headers(HR), json={'stage_id': interview['id']})
    assert res.status_code == 200 and res.json()['status'] == 'interview'

    res = client.post(f'/api/v1/hr/applications/{app.id}/decline', headers=headers(HR), json={'send_email': False})
    assert res.json()['status'] == 'rejected' and res.json()['emails_sent'] == 0 and not mail
    client.patch(f'/api/v1/hr/applications/{app.id}/stage', headers=headers(HR), json={'stage_id': plan[0]['id']})
    db.refresh(app)
    assert app.status == 'reviewed' and app.declined_at is None
    assert client.patch(f'/api/v1/hr/applications/{app.id}/stage', headers=headers(HR),
                        json={'stage_id': 999999}).status_code == 400


def test_a_manual_decline_with_a_template_emails_at_once(client, db, mail):
    job_id = post_job(client).json()['job_id']
    apply(client, db, job_id)
    app = db.query(Application).one()
    res = client.post(f'/api/v1/hr/applications/{app.id}/decline', headers=headers(HR), json={'template_id': 'default'})
    assert res.json()['emails_sent'] == 1 and len(mail) == 1
    assert client.post(f'/api/v1/hr/applications/{app.id}/decline', headers=headers(HR), json={}).status_code == 400


def test_bulk_move_and_reject_stay_inside_the_job(client, db, mail):
    job_id = post_job(client).json()['job_id']
    other = post_job(client, title='Platform Engineer').json()['job_id']
    apply(client, db, job_id)
    app = db.query(Application).one()
    stage = client.get(f'/api/v1/hr/jobs/{job_id}/plan', headers=headers(HR)).json()['stages'][-1]
    bulk = f'/api/v1/hr/jobs/{job_id}/applications/bulk'
    assert client.post(bulk, headers=headers(HR), json={'application_ids': [app.id], 'action': 'move',
                                                         'stage_id': stage['id']}).json()['updated'] == 1
    db.refresh(app)
    assert app.status == 'offer'
    assert client.post(f'/api/v1/hr/jobs/{other}/applications/bulk', headers=headers(HR),
                       json={'application_ids': [app.id], 'action': 'reject'}).status_code == 400
    res = client.post(bulk, headers=headers(HR), json={'application_ids': [app.id], 'action': 'reject', 'send_email': False})
    assert res.json() == {'action': 'reject', 'updated': 1, 'emails_sent': 0}
    assert client.post(bulk, headers=headers(), json={'application_ids': [app.id], 'action': 'reject'}).status_code in (401, 403)


# ── Templates ───────────────────────────────────────────────────────────────

def test_rejection_templates_are_validated_and_values_are_escaped(client, db):
    url = '/api/v1/hr/company/rejection-templates'
    assert client.get(url, headers=headers(HR)).json()['templates'][0]['id'] == 'default'
    bad = client.put(url, headers=headers(HR), json={'templates': [
        {'name': 'Short', 'subject': 'About {salary}', 'body': 'Hello {first_name}, thank you for applying.'}]})
    assert bad.status_code == 400 and '{salary}' in bad.json()['detail']
    ok = client.put(url, headers=headers(HR), json={'templates': [
        {'name': 'After interview', 'subject': 'Update: {job_title}', 'body': 'Hi {first_name}, thank you for interviewing.'}]})
    saved = ok.json()['templates'][0]
    assert ok.status_code == 200 and saved['id'].startswith('t_')
    subject, html = screening.render(saved, first_name='<b>Eve</b>', job_title='Ops', company='Acme')
    assert subject == 'Update: Ops' and '&lt;b&gt;Eve&lt;/b&gt;' in html and '<b>Eve</b>' not in html
