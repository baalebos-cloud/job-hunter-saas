"""ATS interviews and scorecards: booking with a calendar invite, rescheduling and
cancelling, interviewers who only see the people they interview, scorecards hidden
from each other until submitted, and scores that never move anyone."""
from datetime import datetime, timedelta, timezone

import pytest

from backend.app.models.application import Application
from backend.app.models.company import CompanyMember
from backend.app.models.interview import Interview
from backend.app.models.user import User
from backend.app.services import interviews as iv
from backend.test.test_application_forms import HR, post_job
from backend.test.test_ats_screening import apply
from backend.test.test_platform_quality import db, client, headers  # noqa: F401

IVR, HM = 'ivr@example.com', 'hm@example.com'


@pytest.fixture
def mail(monkeypatch, db):
    sent = []

    def deliver(to, subject, body, **k):
        if not subject.startswith('Application sent'):
            sent.append({'to': to, 'subject': subject, 'body': body, 'attachments': k.get('attachments')})
        return True
    monkeypatch.setattr('backend.app.services.support._deliver', deliver)
    # Background notices use their own session in production; here, the test session.
    monkeypatch.setattr('backend.app.routes.hr_interviews._notify', lambda iid, kind: iv.send_notices(db, iid, kind))
    return sent


def teammate(db, email, role, name):
    user = User(email=email, full_name=name, hashed_password='x', is_hr=True, hr_approved=True, is_verified=True)
    db.add(user)
    db.flush()
    db.add(CompanyMember(company_id=1, user_id=user.id, email=email, email_canonical=email, role=role, status='active'))
    db.commit()
    return user


@pytest.fixture
def setup(client, db, mail):
    job_id = post_job(client).json()['job_id']
    apply(client, db, job_id)
    app = db.query(Application).one()
    ivr = teammate(db, IVR, 'interviewer', 'Ivy Reviewer')
    hm = teammate(db, HM, 'hiring_manager', 'Hal Manager')
    plan = client.get(f'/api/v1/hr/jobs/{job_id}/plan', headers=headers(HR)).json()['stages']
    stage = next(s for s in plan if s['kind'] == 'interview')
    hr_id = db.query(User).filter_by(email=HR).one().id
    return {'job_id': job_id, 'app': app, 'ivr': ivr, 'hm': hm, 'stage': stage, 'hr_id': hr_id}


def book(client, s, who=HR, panel=None, **extra):
    start = (datetime.now(timezone.utc) + timedelta(days=2)).replace(microsecond=0).isoformat()
    body = {'stage_id': s['stage']['id'], 'starts_at': start, 'duration_minutes': 45, 'timezone': 'Africa/Lagos',
            'location_kind': 'video', 'location': 'https://meet.example.com/abc-defg',
            'interviewer_ids': panel or [s['ivr'].id, s['hr_id']], 'message': 'Bring a system you have run.', **extra}
    return client.post(f"/api/v1/hr/applications/{s['app'].id}/interviews", headers=headers(who), json=body)


def test_booking_moves_the_applicant_and_emails_an_invite(client, db, mail, setup):
    res = book(client, setup)
    assert res.status_code == 201, res.text
    data = res.json()
    assert data['stage'] == setup['stage']['name'] and [p['name'] for p in data['panel']] == ['Ivy Reviewer', 'HR']
    assert '(Africa/Lagos)' in data['when'] and 'UTC' in data['when']
    app = db.get(Application, setup['app'].id)
    assert app.status == 'interview' and app.stage_id == setup['stage']['id']
    candidate = next(m for m in mail if m['to'] == 'candidate@example.com')
    assert candidate['subject'] == 'Interview: Senior DevOps Engineer at Northwind' and 'Hi Ada' in candidate['body']
    assert 'https://meet.example.com/abc-defg' in candidate['body'] and 'Ivy, HR' in candidate['body']
    invite = candidate['attachments'][0]['content'].decode()
    assert 'METHOD:REQUEST' in invite and 'SEQUENCE:0' in invite and 'ATTENDEE;ROLE=REQ-PARTICIPANT;RSVP=FALSE:mailto:candidate@example.com' in invite
    assert {m['to'] for m in mail} == {'candidate@example.com', IVR, HR}
    seen = client.get('/api/v1/dashboard/applied', headers=headers()).json()[0]['interviews'][0]
    assert seen['status'] == 'scheduled' and seen['location'] == 'https://meet.example.com/abc-defg' and seen['with'] == ['Ivy', 'HR']


def test_booking_is_validated(client, db, mail, setup):
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    assert 'future' in book(client, setup, starts_at=past).json()['detail']
    assert 'link' in book(client, setup, location='meet.example.com').json()['detail']
    assert book(client, setup, timezone='Mars/Base').status_code == 400
    assert book(client, setup, stage_id=999).status_code == 400
    outsider = User(email='x@else.example', hashed_password='x', is_hr=True, hr_approved=True, is_verified=True)
    db.add(outsider)
    db.commit()
    assert 'company team' in book(client, setup, panel=[outsider.id]).json()['detail']
    assert book(client, setup, who=IVR).status_code in (403, 404)          # interviewers cannot book
    assert not mail


def test_reschedule_and_cancel_update_the_same_calendar_event(client, db, mail, setup):
    iid = book(client, setup).json()['id']
    uid = db.get(Interview, iid).uid
    mail.clear()
    later = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
    res = client.patch(f'/api/v1/hr/interviews/{iid}', headers=headers(HR), json={'starts_at': later, 'interviewer_ids': [setup['hr_id']]})
    assert res.status_code == 200 and [p['name'] for p in res.json()['panel']] == ['HR']
    update = next(m for m in mail if m['to'] == 'candidate@example.com')
    assert update['subject'].startswith('Updated interview') and f'UID:{uid}@baalebo.xyz' in update['attachments'][0]['content'].decode()
    assert 'SEQUENCE:1' in update['attachments'][0]['content'].decode()
    mail.clear()
    assert client.post(f'/api/v1/hr/interviews/{iid}/cancel', headers=headers(HR)).json()['status'] == 'cancelled'
    cancelled = next(m for m in mail if m['to'] == 'candidate@example.com')
    ics = cancelled['attachments'][0]['content'].decode()
    assert cancelled['subject'].startswith('Interview cancelled') and 'METHOD:CANCEL' in ics and 'SEQUENCE:2' in ics
    assert client.post(f'/api/v1/hr/interviews/{iid}/cancel', headers=headers(HR)).status_code == 400


def test_interviewers_see_only_the_people_they_interview(client, db, mail, setup):
    job_id = setup['job_id']
    assert client.get(f'/api/v1/hr/jobs/{job_id}/applications', headers=headers(IVR)).status_code == 404   # not on the job yet
    book(client, setup)                                    # booking adds the interviewer to the hiring team
    assert len(client.get(f'/api/v1/hr/jobs/{job_id}/applications', headers=headers(IVR)).json()) == 1
    # A second applicant they do not interview stays hidden, including the resume.
    other = User(email='other@example.com', full_name='Other Person', hashed_password='x', is_verified=True)
    db.add(other)
    db.flush()
    second = Application(user_id=other.id, job_id=job_id, status='submitted_internal', submission_method='baalebos')
    db.add(second)
    db.commit()
    seen = client.get(f'/api/v1/hr/jobs/{job_id}/applications', headers=headers(IVR)).json()
    assert [a['application_id'] for a in seen] == [setup['app'].id]
    assert client.get(f'/api/v1/hr/applications/{second.id}/resume', headers=headers(IVR)).status_code == 404
    assert client.get(f'/api/v1/hr/applications/{second.id}/interviews', headers=headers(IVR)).status_code == 404
    assert len(client.get(f'/api/v1/hr/jobs/{job_id}/applications', headers=headers(HR)).json()) == 2


def started(db, iid):
    row = db.get(Interview, iid)
    row.starts_at = datetime.utcnow() - timedelta(minutes=50)
    db.commit()


def score(client, iid, who, rec, value=3):
    criteria = {c['id'] for c in iv.DEFAULT_CRITERIA}
    return client.put(f'/api/v1/hr/interviews/{iid}/scorecard', headers=headers(who),
                      json={'ratings': {c: value for c in criteria}, 'recommendation': rec, 'notes': 'Clear thinking.'})


def test_scorecards_stay_hidden_until_you_submit_your_own(client, db, mail, setup):
    iid = book(client, setup, panel=[setup['ivr'].id, setup['hm'].id]).json()['id']
    assert score(client, iid, IVR, 'yes').status_code == 400               # not started yet
    started(db, iid)
    assert score(client, iid, HR, 'yes').status_code == 404               # not on this panel
    bad = client.put(f'/api/v1/hr/interviews/{iid}/scorecard', headers=headers(IVR),
                     json={'ratings': {'c_role_skills': 5}, 'recommendation': 'yes'})
    assert bad.status_code == 400 and '1 to 4' in bad.json()['detail']
    assert score(client, iid, IVR, 'strong_yes', 4).status_code == 200

    app_id = setup['app'].id
    hm_view = client.get(f'/api/v1/hr/applications/{app_id}/interviews', headers=headers(HM)).json()
    assert hm_view['can_read_scorecards'] is False and hm_view['interviews'][0]['scorecards'] == []
    assert hm_view['summary'] == {'submitted': 1, 'expected': 2, 'hidden': True}
    listed = client.get(f"/api/v1/hr/jobs/{setup['job_id']}/applications", headers=headers(HM)).json()[0]
    assert listed['scorecards'] == {'submitted': 1, 'expected': 2, 'hidden': True}

    assert score(client, iid, HM, 'no', 2).status_code == 200
    hm_view = client.get(f'/api/v1/hr/applications/{app_id}/interviews', headers=headers(HM)).json()
    assert hm_view['can_read_scorecards'] and len(hm_view['interviews'][0]['scorecards']) == 2
    summary = client.get(f'/api/v1/hr/applications/{app_id}/interviews', headers=headers(HR)).json()['summary']   # admin sees all
    assert summary['average'] == 3.0 and summary['recommendations'] == {'strong_no': 0, 'no': 1, 'yes': 0, 'strong_yes': 1}
    assert db.get(Application, app_id).status == 'interview'               # scores never move anyone

    mine = client.get('/api/v1/hr/interviews/mine', headers=headers(IVR)).json()['interviews'][0]
    assert mine['my_scorecard']['recommendation'] == 'strong_yes' and mine['can_score'] and mine['applicant_name'] == 'Ada Candidate'


def test_stage_criteria_are_validated_and_kept_on_submitted_cards(client, db, mail, setup):
    sid = setup['stage']['id']
    url = f'/api/v1/hr/stages/{sid}/scorecard'
    assert client.put(url, headers=headers(HR), json={'criteria': [{'label': 'Go'}, {'label': 'go'}]}).status_code == 400
    saved = client.put(url, headers=headers(HR), json={'criteria': [{'label': 'Kubernetes depth'}, {'label': 'Incident handling'}]})
    assert saved.status_code == 200 and [c['label'] for c in saved.json()['criteria']] == ['Kubernetes depth', 'Incident handling']
    assert client.put(url, headers=headers(HM), json={'criteria': [{'label': 'Other'}]}).status_code == 403
    plan = client.get(f"/api/v1/hr/jobs/{setup['job_id']}/plan", headers=headers(HR)).json()['stages']
    assert next(s for s in plan if s['id'] == sid)['scorecard_is_default'] is False


def test_ics_lines_are_folded_and_text_escaped():
    row = Interview(uid='abc', starts_at=datetime(2027, 1, 5, 13, 0), duration_minutes=30, timezone='UTC',
                    location_kind='onsite', location='1 Long Road, Lagos; Floor 2', sequence=0)
    text = iv.ics(row, title='Interview: ' + 'Very long title ' * 8, description='Line one\nLine two',
                  organizer_name='Acme, Inc.', attendees=['a@example.com']).decode()
    assert all(len(line.encode()) <= 75 for line in text.split('\r\n'))
    assert 'LOCATION:1 Long Road\\, Lagos\\; Floor 2' in text and 'DESCRIPTION:Line one\\nLine two' in text
    assert 'DTSTART:20270105T130000Z' in text and 'DTEND:20270105T133000Z' in text
