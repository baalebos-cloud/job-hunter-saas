"""ATS readability check: every uploaded resume is checked (no AI), the result
explains what to fix, it never blocks anything, and employers see the score of
the resume each applicant sent."""
import io

from docx import Document
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from backend.app.models.application import Application
from backend.app.models.resume import Resume
from backend.app.models.user import ProfileResume
from backend.app.services import ats_check
from backend.app.utils.pdf_generator import export_resume
from backend.test.test_application_forms import DETAILS, HR, good_answers, ids, post_job
from backend.test.test_platform_quality import db, client, headers  # noqa: F401
from backend.test.test_resume_extraction import two_column_pdf

RESUME = {
    'name': 'Jordan Lee', 'title': 'Platform Engineer', 'contact': 'jordan@example.org | +234 803 123 4567 | Lagos',
    'summary': 'Platform engineer running Kubernetes on AWS for six product teams across two regions. ' * 5,
    'skills': {'Cloud': ['AWS', 'GCP'], 'IaC': ['Terraform', 'Ansible']},
    'experience': [{'role': 'DevOps Engineer', 'company': 'Litware', 'location': 'Lagos', 'dates': 'Jan 2022 - Present',
                    'bullets': ['Migrated 40 services to Kubernetes on AWS EKS and cut hosting cost by 20 percent.'] * 8},
                   {'role': 'Cloud Engineer', 'company': 'Adatum', 'location': 'Lagos', 'dates': 'Mar 2019 - Dec 2021',
                    'bullets': ['Set up Prometheus alerting for 120 hosts across three regions.'] * 6}],
    'education': [{'degree': 'B.Sc. Computer Science', 'institution': 'University of Lagos', 'year': '2018'}],
}


def statuses(report):
    return {c['id']: c['status'] for c in report['checks']}


def scanned_pdf() -> bytes:
    """A page with no text layer, like a scan or a photo of a resume."""
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=A4)
    c.rect(40, 400, 500, 300, fill=1)
    c.save()
    return out.getvalue()


def word_resume(contact_in_header: bool, table: bool) -> bytes:
    doc = Document()
    contact = 'Ada Obi | ada@example.org | +234 803 123 4567'
    if contact_in_header:
        doc.sections[0].header.paragraphs[0].text = contact
    else:
        doc.add_paragraph(contact)
    doc.add_paragraph('Professional Summary')
    doc.add_paragraph('Finance analyst with six years in budgeting and reporting for retail groups. ' * 4)
    doc.add_paragraph('Work Experience')
    for year in (2018, 2021):
        doc.add_paragraph(f'Analyst, Contoso  Mar {year} – Jun {year + 2}')
        for _ in range(6):
            doc.add_paragraph('Built monthly forecasts in Excel and Power BI that cut reporting time by 30 percent.')
    doc.add_paragraph('Education')
    doc.add_paragraph('B.Sc. Accounting, University of Ibadan, 2017')
    doc.add_paragraph('Skills')
    if table:
        t = doc.add_table(rows=1, cols=2)
        t.cell(0, 0).text, t.cell(0, 1).text = 'Excel', 'Power BI'
    else:
        doc.add_paragraph('Excel, Power BI, IFRS')
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def test_a_baalebos_resume_is_easy_to_read():
    report = ats_check.check(export_resume(RESUME, 'NG').pdf, 'resume.pdf')
    assert report['score'] == 100 and report['grade'] == 'good' and report['issues'] == 0
    assert set(statuses(report).values()) == {'pass'}


def test_two_columns_and_missing_contact_are_flagged_with_fixes():
    report = ats_check.check(two_column_pdf(), 'cv.pdf')
    s = statuses(report)
    assert s['text'] == 'pass' and s['layout'] == 'warn' and s['contact'] == 'fail'
    layout = next(c for c in report['checks'] if c['id'] == 'layout')
    assert 'two columns' in layout['detail'] and report['score'] < ats_check.GOOD


def test_a_scanned_resume_fails_the_text_check():
    report = ats_check.check(scanned_pdf(), 'scan.pdf')
    assert statuses(report) == {'text': 'fail'} and report['grade'] == 'poor' and report['score'] <= 10


def test_word_header_contact_and_tables_are_warnings_only():
    clean = ats_check.check(word_resume(False, False), 'cv.docx')
    assert clean['grade'] == 'good' and set(statuses(clean).values()) == {'pass'}
    messy = ats_check.check(word_resume(True, True), 'cv.docx')
    s = statuses(messy)
    assert s['header'] == 'warn' and s['layout'] == 'warn' and 'fail' not in s.values()
    assert messy['score'] < clean['score']


def test_a_broken_file_never_raises_and_the_report_has_no_resume_text():
    report = ats_check.check(b'%PDF-1.4 broken', 'x.pdf')
    assert report['score'] == 0 and statuses(report) == {'text': 'fail'}
    good = ats_check.check(word_resume(False, False), 'cv.docx')
    assert 'ada@example.org' not in str(good) and 'Contoso' not in str(good)


def test_profile_upload_is_checked_and_older_uploads_are_checked_once(client, db):
    res = client.post('/api/v1/profile/resume', headers=headers(),
                      files={'file': ('cv.pdf', two_column_pdf(), 'application/pdf')})
    assert res.status_code == 200                                   # a low score never blocks the upload
    report = res.json()['resume']['ats_check']
    assert report['version'] == ats_check.VERSION and report['grade'] in ('fair', 'poor')
    record = db.get(ProfileResume, 2)
    record.ats_check = None                                         # kept before the check existed
    db.commit()
    again = client.get('/api/v1/profile/resume', headers=headers()).json()['resume']['ats_check']
    assert again['score'] == report['score'] and db.get(ProfileResume, 2).ats_check is not None


def test_employer_sees_the_readability_of_the_resume_each_applicant_sent(client, db, monkeypatch):
    monkeypatch.setattr('backend.app.services.support._deliver', lambda *a, **k: True)
    job_id = post_job(client).json()['job_id']
    report = ats_check.check(export_resume(RESUME, 'NG').pdf, 'resume.pdf')
    db.add(Resume(owner_id=2, filename='optimized_mine.pdf', content=b'%PDF',
                  analysis_data={'job_id': job_id, 'overall_score': 80, 'ats_check': report}))
    db.commit()
    res = client.post(f'/api/v1/jobs/{job_id}/apply', headers=headers(), json={
        'resume_id': 'mine', 'details': DETAILS, 'answers': good_answers(ids(client, job_id)), 'consent': True})
    assert res.status_code == 200
    assert db.query(Application).one().readability == {'score': 100, 'grade': 'good', 'label': 'Easy for ATS to read',
                                                         'issues': []}
    seen = client.get(f'/api/v1/hr/jobs/{job_id}/applications', headers=headers(HR)).json()[0]
    assert seen['readability']['score'] == 100 and seen['ats_score'] == 80


def test_summary_lists_issue_labels_only():
    assert ats_check.summary(None) is None
    report = ats_check.check(two_column_pdf(), 'cv.pdf')
    short = ats_check.summary(report)
    assert set(short) == {'score', 'grade', 'label', 'issues'}
    assert 'Simple one-column layout' in short['issues'] and 'Contact details' in short['issues']


def _pdf_with_header(*lines) -> bytes:
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=A4)
    for i, line in enumerate(lines):
        c.drawString(60, 780 - i * 16, line)
    c.save()
    return out.getvalue()


def contact_check(*lines):
    report = ats_check.check(_pdf_with_header('Ada Obi', *lines, 'Experience', 'Engineer, Contoso 2020 - 2023'), 'cv.pdf')
    return next(c for c in report['checks'] if c['id'] == 'contact')


def test_a_phone_number_is_optional_and_profile_links_count():
    email_and_links = contact_check('ada@example.org | linkedin.com/in/ada-obi | github.com/adaobi')
    assert email_and_links['status'] == 'pass'
    assert email_and_links['detail'].startswith('Email, LinkedIn and GitHub found') and 'phone' not in email_and_links['detail']
    assert contact_check('ada@example.org')['status'] == 'pass'
    links_only = contact_check('linkedin.com/in/ada-obi | github.com/adaobi')
    assert links_only['status'] == 'warn' and 'no email address' in links_only['detail']
    assert contact_check('Lagos, Nigeria')['status'] == 'fail'
