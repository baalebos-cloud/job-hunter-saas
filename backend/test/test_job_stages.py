"""ATS phase 2: job status, departments and offices, and each job's interview plan."""
import pytest

from backend.app.models.application import Application
from backend.app.models.company import Department, InterviewStage
from backend.app.models.job import Job
from backend.app.models.user import User
from backend.test.test_platform_quality import db, client, headers  # noqa: F401

HR = 'hr@example.com'


@pytest.fixture(autouse=True)
def _clean_state():
    from backend.app.main import reset_rate_limits
    from backend.app.services import audit
    reset_rate_limits()
    yield
    audit.flush()


def post(client, **extra):
    body = {'title': 'Senior DevOps Engineer', 'company': 'Northwind', 'location': 'Lagos',
            'description': 'Kubernetes and Terraform.', **extra}
    res = client.post('/api/v1/hr/jobs', json=body, headers=headers(HR))
    assert res.status_code == 200, res.text
    return res.json()['job_id']


def jobs(client, who=HR):
    return {j['id']: j for j in client.get('/api/v1/hr/jobs', headers=headers(who)).json()}


def test_new_job_gets_the_default_plan_and_is_on_the_board_when_open(client, db):
    job_id = post(client)
    job = jobs(client)[job_id]
    assert job['job_status'] == 'open' and job['is_active'] is True
    assert [s['name'] for s in job['pipeline']] == ['Application review', 'Phone screen', 'Interview', 'Offer']
    assert [s['kind'] for s in job['pipeline']] == ['review', 'interview', 'interview', 'offer']


def test_drafts_and_closed_jobs_are_off_the_board_and_closed_ones_refuse_applications(client, db):
    draft = post(client, title='Product Designer', status='draft')
    assert db.get(Job, draft).is_active is False
    assert client.post('/api/v1/hr/jobs', headers=headers(HR), json={
        'title': 'X', 'company': 'N', 'location': 'L', 'description': 'D', 'status': 'closed'}).status_code == 400
    job_id = post(client)
    res = client.put(f'/api/v1/hr/jobs/{job_id}', json={'status': 'closed'}, headers=headers(HR))
    assert res.status_code == 200 and res.json()['is_active'] is False
    assert client.post(f'/api/v1/jobs/{job_id}/apply', json={}, headers=headers()).status_code == 404
    # Reopening puts it back on the board.
    assert client.put(f'/api/v1/hr/jobs/{job_id}', json={'status': 'open'}, headers=headers(HR)).json()['is_active'] is True


def test_departments_offices_and_job_details(client, db):
    s = client.post('/api/v1/hr/company/departments', json={'name': '  Engineering '}, headers=headers(HR)).json()
    dept = s['departments'][0]['id']
    s = client.post('/api/v1/hr/company/offices', json={'name': 'Lagos', 'country': 'Nigeria'}, headers=headers(HR)).json()
    office = s['offices'][0]['id']
    assert s['offices'][0]['country'] == 'Nigeria'
    assert client.post('/api/v1/hr/company/departments', json={'name': 'engineering'}, headers=headers(HR)).status_code == 409
    job_id = post(client, department_id=dept, office_id=office, employment_type='Contract', openings=2,
                  salary_range='€60k–70k / year')
    job = jobs(client)[job_id]
    assert (job['department'], job['office'], job['employment_type'], job['openings']) == ('Engineering', 'Lagos', 'Contract', 2)
    assert job['salary_range'] == '€60k–70k / year'        # free text: any currency or period
    assert client.put(f'/api/v1/hr/jobs/{job_id}', json={'employment_type': 'Gig'}, headers=headers(HR)).status_code == 400
    assert client.put(f'/api/v1/hr/jobs/{job_id}', json={'openings': 0}, headers=headers(HR)).status_code == 400
    # Removing a department keeps the job, without a department.
    client.delete(f'/api/v1/hr/company/departments/{dept}', headers=headers(HR))
    assert jobs(client)[job_id]['department'] is None and db.query(Department).count() == 0


def test_another_companys_department_cannot_be_used(client, db):
    db.add(User(email='boss@other.example', hashed_password='x', is_hr=True, is_verified=True, hr_approved=True,
                company_name='Other'))
    db.commit()
    other = client.post('/api/v1/hr/company/departments', json={'name': 'Secret'},
                        headers=headers('boss@other.example')).json()['departments'][0]['id']
    res = client.post('/api/v1/hr/jobs', headers=headers(HR), json={
        'title': 'X', 'company': 'N', 'location': 'L', 'description': 'D', 'department_id': other})
    assert res.status_code == 400


def test_editing_a_plan_renames_reorders_adds_and_protects_busy_stages(client, db):
    job_id = post(client)
    plan = client.get(f'/api/v1/hr/jobs/{job_id}/plan', headers=headers(HR)).json()['stages']
    screen, interview = plan[1], plan[2]
    res = client.put(f'/api/v1/hr/jobs/{job_id}/plan', headers=headers(HR), json={'stages': [
        {'id': interview['id'], 'name': 'Technical interview'}, {'id': screen['id'], 'name': 'Phone screen'},
        {'name': 'Final interview'}]})
    assert res.status_code == 200, res.text
    names = [s['name'] for s in res.json()['stages']]
    assert names == ['Application review', 'Technical interview', 'Phone screen', 'Final interview', 'Offer']
    # A stage holding an applicant can't be removed.
    db.add(Application(user_id=2, job_id=job_id, status='interview', stage_id=screen['id']))
    db.commit()
    res = client.put(f'/api/v1/hr/jobs/{job_id}/plan', headers=headers(HR), json={'stages': [
        {'id': interview['id'], 'name': 'Technical interview'}]})
    assert res.status_code == 409 and 'Phone screen' in res.json()['detail']
    # Names must be unique and can't reuse the fixed first/last stages.
    bad = client.put(f'/api/v1/hr/jobs/{job_id}/plan', headers=headers(HR), json={'stages': [{'name': 'Offer'}]})
    assert bad.status_code == 400


def test_company_default_plan_applies_to_new_jobs_only(client, db):
    first = post(client)
    res = client.put('/api/v1/hr/company/default-stages', json={'stages': ['Recruiter call', 'Take-home task', 'Panel']},
                     headers=headers(HR))
    assert res.json()['default_stages'] == ['Application review', 'Recruiter call', 'Take-home task', 'Panel', 'Offer']
    second = post(client, title='Platform Engineer')
    listing = jobs(client)
    assert [s['name'] for s in listing[first]['pipeline']][1] == 'Phone screen'
    assert [s['name'] for s in listing[second]['pipeline']][1:4] == ['Recruiter call', 'Take-home task', 'Panel']


def test_existing_jobs_and_applications_are_placed_on_first_use(client, db):
    hr = db.query(User).filter_by(email=HR).first()
    client.get('/api/v1/hr/workspace', headers=headers(HR))                    # creates the workspace
    from backend.app.models.company import CompanyMember
    company_id = db.query(CompanyMember).filter_by(user_id=hr.id).first().company_id
    legacy = Job(title='Legacy', company='N', hr_user_id=hr.id, company_id=company_id, posted_by_hr=True, is_active=True)
    db.add(legacy)
    db.commit()
    db.add_all([Application(user_id=2, job_id=legacy.id, status='pending'),
                Application(user_id=1, job_id=legacy.id, status='interview'),
                Application(user_id=4, job_id=legacy.id, status='offer')])
    db.commit()
    job = jobs(client)[legacy.id]
    assert job['job_status'] == 'open'
    counts = {s['name']: s['count'] for s in job['pipeline']}
    assert counts == {'Application review': 1, 'Phone screen': 0, 'Interview': 1, 'Offer': 1}


def test_changing_status_moves_the_application_to_the_matching_stage(client, db):
    job_id = post(client)
    app = Application(user_id=2, job_id=job_id, status='submitted_internal')
    db.add(app)
    db.commit()
    jobs(client)                                                              # places it in review
    client.patch(f'/api/v1/hr/applications/{app.id}/status?new_status=interview', headers=headers(HR))
    db.refresh(app)
    assert db.get(InterviewStage, app.stage_id).name == 'Interview'
    client.patch(f'/api/v1/hr/applications/{app.id}/status?new_status=rejected', headers=headers(HR))
    db.refresh(app)
    assert db.get(InterviewStage, app.stage_id).name == 'Interview'          # rejected keeps its stage
    listed = client.get(f'/api/v1/hr/jobs/{job_id}/applications', headers=headers(HR)).json()[0]
    assert listed['stage'] == 'Interview' and listed['status'] == 'rejected'


def test_only_admins_change_company_settings_and_recruiters_edit_plans(client, db, monkeypatch):
    from backend.app.routes import hr_team
    sent = []
    monkeypatch.setattr(hr_team, '_send_invite', lambda inviter, company, row, raw: sent.append(raw))
    client.post('/api/v1/hr/team/invites', json={'email': 'rec@northwind.example', 'role': 'recruiter'}, headers=headers(HR))
    client.post('/api/v1/hr/team/accept', json={'token': sent[-1], 'full_name': 'Rita', 'password': 'a-strong-password'})
    rec = 'rec@northwind.example'
    assert client.post('/api/v1/hr/company/departments', json={'name': 'Data'}, headers=headers(rec)).status_code == 403
    assert client.get('/api/v1/hr/company/settings', headers=headers(rec)).json()['can_manage'] is False
    job_id = post(client)
    assert client.put(f'/api/v1/hr/jobs/{job_id}/plan', json={'stages': [{'name': 'Call'}]},
                      headers=headers(rec)).status_code == 200


def test_open_roles_counter_counts_only_open_jobs(client, db):
    post(client)
    post(client, title='Designer', status='draft')
    stats = client.get('/api/v1/hr/dashboard', headers=headers(HR)).json()
    assert stats['open_jobs'] == 1 and stats['total_jobs_posted'] == 2
