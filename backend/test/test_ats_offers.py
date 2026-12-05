"""ATS offers and reports: drafting, optional Admin approval, sending, versions, the
candidate's answer (accepting marks Hired; declining moves nobody), expiry, access by
role, and reports that are totals only."""
from datetime import date, datetime, timedelta

import pytest

from backend.app.models.application import Application
from backend.app.models.company import Company
from backend.app.models.offer import Offer
from backend.app.services import offers as of
from backend.app.services import reports
from backend.test.test_application_forms import HR, post_job
from backend.test.test_ats_interviews import HM, IVR, teammate
from backend.test.test_ats_screening import apply
from backend.test.test_platform_quality import db, client, headers  # noqa: F401

REC = 'rec@example.com'


@pytest.fixture
def mail(monkeypatch, db):
    sent = []

    def deliver(to, subject, body, **k):
        if not subject.startswith('Application sent'):
            sent.append({'to': to, 'subject': subject, 'body': body})
        return True
    monkeypatch.setattr('backend.app.services.support._deliver', deliver)
    monkeypatch.setattr('backend.app.routes.hr_offers._notify', lambda oid, kind, actor=None: of.notify(db, oid, kind, actor))
    monkeypatch.setattr('backend.app.routes.dashboard._notify_offer_team', lambda oid, kind: of.notify(db, oid, kind))
    return sent


@pytest.fixture
def setup(client, db, mail):
    job_id = post_job(client).json()['job_id']
    apply(client, db, job_id)
    app = db.query(Application).one()
    rec = teammate(db, REC, 'recruiter', 'Rae Recruiter')
    hm = teammate(db, HM, 'hiring_manager', 'Hal Manager')
    ivr = teammate(db, IVR, 'interviewer', 'Ivy Reviewer')
    return {'job_id': job_id, 'app': app, 'rec': rec, 'hm': hm, 'ivr': ivr}


def body(**extra):
    today = date.today()
    return {'title': 'Senior DevOps Engineer', 'pay_amount': '85000', 'currency': 'usd', 'pay_period': 'year',
            'start_date': (today + timedelta(days=30)).isoformat(), 'expires_on': (today + timedelta(days=7)).isoformat(),
            'message': 'We would love you to join.', **extra}


def draft(client, s, who=HR, **extra):
    return client.post(f"/api/v1/hr/applications/{s['app'].id}/offers", headers=headers(who), json=body(**extra))


def test_offer_is_drafted_sent_and_accepted_by_the_candidate(client, db, mail, setup):
    res = draft(client, setup)
    assert res.status_code == 201, res.text
    offer = res.json()
    assert offer['status'] == 'draft' and offer['version'] == 1 and offer['currency'] == 'USD'
    assert offer['pay'] == 'USD 85,000 per year'
    assert not mail                                                      # nothing goes out for a draft
    assert client.get('/api/v1/dashboard/applied', headers=headers()).json()[0]['offer'] is None

    sent = client.post(f"/api/v1/hr/offers/{offer['id']}/send", headers=headers(HR))
    assert sent.status_code == 200 and sent.json()['status'] == 'sent'
    app = db.get(Application, setup['app'].id)
    assert app.status == 'offer'                                         # moved to the offer stage
    letter = next(m for m in mail if m['to'] == 'candidate@example.com')
    assert letter['subject'] == 'Job offer: Senior DevOps Engineer at Northwind' and 'USD 85,000 per year' in letter['body']

    seen = client.get('/api/v1/dashboard/applied', headers=headers()).json()[0]
    assert seen['offer']['can_respond'] and seen['offer']['pay'] == 'USD 85,000 per year'
    assert 'created_by' not in seen['offer'] and 'approved_by' not in seen['offer']   # internal details stay internal
    mail.clear()
    res = client.post(f"/api/v1/dashboard/offers/{offer['id']}/respond", headers=headers(), json={'decision': 'accept'})
    assert res.status_code == 200 and res.json()['status'] == 'hired'
    assert db.get(Application, app.id).status == 'hired'
    assert [m['to'] for m in mail] == [HR] and mail[0]['subject'].startswith('Offer accepted')
    assert client.post(f"/api/v1/dashboard/offers/{offer['id']}/respond", headers=headers(),
                       json={'decision': 'decline'}).status_code == 400
    assert draft(client, setup).status_code == 409                      # already accepted


def test_decline_moves_nobody_and_a_new_version_replaces_the_old(client, db, mail, setup):
    first = draft(client, setup).json()
    client.post(f"/api/v1/hr/offers/{first['id']}/send", headers=headers(HR))
    assert draft(client, setup).status_code == 201                       # a revision is a new draft (version 2)
    assert draft(client, setup).status_code == 409                       # only one draft at a time
    second = db.query(Offer).filter_by(version=2).one()
    client.patch(f'/api/v1/hr/offers/{second.id}', headers=headers(HR), json=body(pay_amount='92500.50'))
    mail.clear()
    client.post(f'/api/v1/hr/offers/{second.id}/send', headers=headers(HR))
    assert db.get(Offer, first['id']).status == 'revised'                # every version is kept
    update = next(m for m in mail if m['to'] == 'candidate@example.com')
    assert update['subject'].startswith('Updated offer') and 'USD 92,500.50 per year' in update['body']
    assert client.post(f"/api/v1/dashboard/offers/{first['id']}/respond", headers=headers(),
                       json={'decision': 'accept'}).status_code == 400   # the old version cannot be accepted
    res = client.post(f'/api/v1/dashboard/offers/{second.id}/respond', headers=headers(),
                      json={'decision': 'decline', 'note': 'I accepted another role.'})
    assert res.json()['offer']['status'] == 'declined'
    assert db.get(Application, setup['app'].id).status == 'offer'         # nobody moved
    versions = client.get(f"/api/v1/hr/applications/{setup['app'].id}/offers", headers=headers(HR)).json()['offers']
    assert [(o['version'], o['status']) for o in versions] == [(2, 'declined'), (1, 'revised')]
    assert versions[0]['response_note'] == 'I accepted another role.'


def test_approval_withdrawal_and_roles(client, db, mail, setup):
    db.query(Company).one().offer_approval_required = True
    db.commit()
    offer = draft(client, setup, who=REC).json()
    res = client.post(f"/api/v1/hr/offers/{offer['id']}/send", headers=headers(REC))
    assert res.json()['status'] == 'awaiting_approval'
    assert [m['to'] for m in mail] == [HR] and mail[0]['subject'].startswith('Offer awaiting your approval')
    assert client.post(f"/api/v1/hr/offers/{offer['id']}/approve", headers=headers(REC)).status_code == 403
    assert client.post(f"/api/v1/hr/offers/{offer['id']}/return", headers=headers(HR)).json()['status'] == 'draft'
    client.post(f"/api/v1/hr/offers/{offer['id']}/send", headers=headers(REC))
    mail.clear()
    approved = client.post(f"/api/v1/hr/offers/{offer['id']}/approve", headers=headers(HR)).json()
    assert approved['status'] == 'sent' and approved['approved_by'] == 'HR'
    assert any(m['to'] == 'candidate@example.com' for m in mail)

    # Hiring managers on the job can read offers but not make them; interviewers see nothing.
    client.put(f"/api/v1/hr/jobs/{setup['job_id']}/team", headers=headers(HR),
               json={'members': [{'user_id': setup['hm'].id, 'role': 'hiring_manager'}]})
    hm_view = client.get(f"/api/v1/hr/applications/{setup['app'].id}/offers", headers=headers(HM))
    assert hm_view.status_code == 200 and hm_view.json()['can_make'] is False
    assert draft(client, setup, who=HM).status_code == 403
    assert client.get(f"/api/v1/hr/applications/{setup['app'].id}/offers", headers=headers(IVR)).status_code == 404
    assert client.get('/api/v1/hr/reports', headers=headers(IVR)).status_code == 403

    mail.clear()
    withdrawn = client.post(f"/api/v1/hr/offers/{offer['id']}/withdraw", headers=headers(REC)).json()
    assert withdrawn['status'] == 'withdrawn' and mail[0]['subject'].startswith('Offer withdrawn')
    assert client.get('/api/v1/dashboard/applied', headers=headers()).json()[0]['offer']['status'] == 'withdrawn'
    assert db.get(Application, setup['app'].id).status == 'offer'


def test_offer_fields_are_validated(client, db, mail, setup):
    today = date.today()
    assert 'greater than zero' in draft(client, setup, pay_amount='0').json()['detail']
    assert 'currency' in draft(client, setup, currency='dollars').json()['detail']
    assert draft(client, setup, pay_period='fortnight').status_code == 400
    assert 'on or before the start date' in draft(client, setup, expires_on=(today + timedelta(days=40)).isoformat()).json()['detail']
    assert draft(client, setup, start_date=(today - timedelta(days=1)).isoformat()).status_code == 400


def test_offers_expire_at_the_end_of_the_respond_by_day(client, db, mail, setup):
    offer = draft(client, setup).json()
    client.post(f"/api/v1/hr/offers/{offer['id']}/send", headers=headers(HR))
    row = db.get(Offer, offer['id'])
    row.expires_on = date.today() - timedelta(days=1)
    db.commit()
    assert client.get('/api/v1/dashboard/applied', headers=headers()).json()[0]['offer']['status'] == 'expired'
    assert client.post(f"/api/v1/dashboard/offers/{offer['id']}/respond", headers=headers(),
                       json={'decision': 'accept'}).status_code == 400
    mail.clear()
    from backend.app.services.job_automation import run_tick
    assert run_tick(db)['offers_expired'] == 1
    assert db.get(Offer, offer['id']).status == 'expired'
    assert any(m['to'] == HR and m['subject'].startswith('Offer expired') for m in mail)
    assert db.get(Application, setup['app'].id).status == 'offer'         # nobody moved


def test_reports_are_totals_from_recorded_data(client, db, mail, setup):
    app = db.get(Application, setup['app'].id)
    app.source = 'linkedin'
    db.commit()
    offer = draft(client, setup).json()
    client.post(f"/api/v1/hr/offers/{offer['id']}/send", headers=headers(HR))
    client.post(f"/api/v1/dashboard/offers/{offer['id']}/respond", headers=headers(), json={'decision': 'accept'})

    report = client.get('/api/v1/hr/reports?days=90', headers=headers(HR)).json()
    assert report['applications'] == 1
    assert [(r['label'], r['reached']) for r in report['funnel']] == [
        ('Applied', 1), ('Reached an interview stage', 1), ('Reached the offer stage', 1), ('Hired', 1)]
    assert report['offers']['sent'] == 1 and report['offers']['accepted'] == 1 and report['offers']['acceptance_pct'] == 100
    assert report['time_to_hire']['hires'] == 1
    assert report['sources'] == [{'label': 'linkedin', 'count': 1}]
    text = str(report)
    assert 'candidate@example.com' not in text and 'Ada' not in text     # totals only

    per_job = client.get(f"/api/v1/hr/reports?job_id={setup['job_id']}&days=0", headers=headers(HR)).json()
    assert per_job['funnel'][-1] == {'label': 'Hired', 'kind': 'hired', 'reached': 1, 'here_now': None, 'moved_on_pct': 100}
    assert per_job['time_in_stage'][0]['count'] == 1                      # application review -> offer stage
    csv = client.get('/api/v1/hr/reports.csv?days=90', headers=headers(HR))
    assert csv.status_code == 200 and 'Offers,Accepted,1' in csv.text
    assert client.get('/api/v1/hr/reports?days=7', headers=headers(HR)).status_code == 400


def test_source_is_cleaned():
    assert reports.clean_source('https://www.LinkedIn.com/feed?x=1') == 'linkedin.com'
    assert reports.clean_source('') == 'direct'
    assert reports.clean_source('=cmd|x') == 'cmdx'
    assert of.validate(body(pay_amount='1,250.5'))['pay_amount'] == of.Decimal('1250.50')
    assert datetime  # noqa: B018 - imported for clarity in other tests
