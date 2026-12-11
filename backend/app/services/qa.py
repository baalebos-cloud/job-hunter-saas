"""AI Evaluation & QA: test cases, test runs, findings, metrics and reports.

The department has two tracks:
- AI Evaluation: response accuracy, hallucination detection, consistency,
  prompt testing, output quality and model performance.
- Software QA: functional, API and reliability testing, the regression suite
  and bug reporting.

Every metric is computed from logged runs and findings. Nothing is typed in.

Who does what:
- ``qa:read``    reads everything in the QA tab.
- ``qa:manage``  (the analyst) writes test cases, logs runs, reports findings,
                 adds screenshots and retests fixes (verified, or reopened).
- ``qa:triage``  (the owner) accepts or rejects findings, sets severity, marks
                 them fixed and closes them.

Anyone doing ``qa:manage`` work must first accept the current guidelines.
The QA department sees no user accounts, support requests, finance, legal or
personal data: everything here is test data written by the team.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import uuid
from datetime import date, datetime

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.models.qa import (QaFinding, QaFindingEvent, QaFindingFile, QaGuidelineAck, QaRun,
                                   QaRunCheck, QaTestCase)
from backend.app.models.user import User
from backend.app.services import resume_storage as storage

logger = logging.getLogger(__name__)


class WorkflowError(Exception):
    """A move the status flow does not allow (HTTP 409)."""


GUIDELINES_VERSION = 1
GUIDELINES = [
    ('Made-up data only', 'Use made-up resumes and job descriptions. Never upload or paste a real person\'s resume, '
                          'name, email or phone number.'),
    ('Your own test account only', 'Test with your own test account. Never sign in as, or look at, another user\'s '
                                   'account.'),
    ('Security issues go to the founder privately', 'If you find a security issue, report it only to the founder. '
                                                     'Never exploit it, go further with it, or share it.'),
    ('No load testing', 'Do not load-test, stress-test or run automated attacks against the live site.'),
    ('No real payments', 'Do not make real payments. Billing is tested only in test mode or with a complimentary '
                         'plan.'),
    ('Keep findings confidential', 'Findings, screenshots and test results stay inside Baalebos. Do not post or '
                                   'share them anywhere else.'),
    ('Do not test other platforms', 'Do not scrape, test or probe other job sites or platforms.'),
    ('One finding per report', 'Report one problem per finding, with the steps to reproduce it and a screenshot of '
                               'test data.'),
    ('The founder decides', 'The founder decides what gets fixed and when. A rejected finding always gets a reason.'),
    ('Retest every fix', 'Retest every finding marked fixed, then mark it verified or reopen it with a note.'),
]

RHYTHM = [
    ('Monday', 'The founder sets the week\'s focus areas. The analyst writes or updates the test cases for them.'),
    ('During the week', 'Run the test cases, log every run, and report findings as you find them.'),
    ('Friday', 'The founder triages new findings. The analyst retests everything marked fixed.'),
    ('Monthly', 'Review the monthly QA summary together and agree the next month\'s focus areas.'),
]

TRACKS = {
    'ai_eval': ('AI Evaluation', 'How well the AI performs: accuracy, hallucinations, consistency, prompts, output '
                                 'quality and speed.'),
    'software_qa': ('Software QA', 'Whether the product works: features, the API, regressions, reliability and bug '
                                   'reports.'),
}
# The focus of a test case. The track follows from it.
CATEGORIES = {
    'accuracy': ('ai_eval', 'Response accuracy', 'The output is correct for the resume and job description given.'),
    'hallucination': ('ai_eval', 'Hallucination detection', 'The output contains nothing that is not in the source '
                                                            'resume.'),
    'consistency': ('ai_eval', 'Consistency', 'The same input, run again, gives the same facts and a similar score.'),
    'prompt': ('ai_eval', 'Prompt testing', 'Unusual, empty, very long or adversarial inputs are handled safely.'),
    'output_quality': ('ai_eval', 'Output quality', 'Wording, structure, length, layout and region rules.'),
    'performance': ('ai_eval', 'Model performance', 'How long a result takes and how often a run completes.'),
    'functional': ('software_qa', 'Functional testing', 'A feature does what it should, end to end.'),
    'api': ('software_qa', 'API testing', 'Endpoints return the right status codes, fields and error messages.'),
    'reliability': ('software_qa', 'Reliability', 'Uploads, exports, emails and payments complete without errors or '
                                                  'timeouts.'),
}
STRUCTURE = [
    ('Test cases', 'Each case has a track, a focus, a product area, steps, made-up inputs, the expected result and '
                   'a pass rule. Cases marked for the regression suite are rerun before every release.'),
    ('Evaluation results', 'Every run records pass, fail or blocked and the build tested. AI Evaluation runs also '
                           'record a quality score from 1 to 5, a pass or fail for each rubric check, and the '
                           'response time.'),
    ('Issue tracking', 'Problems become findings with a severity, steps to reproduce and screenshots, and move '
                       'through New, Accepted, Fixed, Verified and Closed. Every change is recorded.'),
    ('Performance metrics', 'Pass rate, average quality score, hallucination rate, consistency, response time, '
                            'regressions, time to fix and reopen rate, worked out from the logged runs and findings.'),
    ('Reporting', 'A monthly summary, a six-month trend and a CSV report of counts and rates.'),
]
MAX_SCORE = 5
MAX_RESPONSE_SECONDS = 600
HALLUCINATION_CHECKS = ('invented', 'changed_facts')
TREND_MONTHS = 6

AREAS = {
    'resume_tailoring': 'Resume tailoring',
    'ats_check': 'ATS check',
    'match_score': 'Match score and skills',
    'export': 'PDF and DOCX export',
    'job_board': 'Job board and job alerts',
    'employer_ats': 'Employer ATS',
    'billing': 'Plans and billing (test mode)',
    'account': 'Sign-up, sign-in and account',
    'other': 'Other',
}
KINDS = {'bug': 'Bug', 'ai_quality': 'AI quality', 'ux': 'User experience'}
SEVERITIES = {
    's1': ('S1 Critical', 'Invented content, data exposure or payment failure'),
    's2': ('S2 Major', 'A main feature gives a wrong result or does not work'),
    's3': ('S3 Minor', 'Works, but is wrong in a small or confusing way'),
    's4': ('S4 Cosmetic', 'Wording, spacing or appearance only'),
}
# The AI quality rubric: each check carries the severity a failure gets.
RUBRIC = {
    'invented': ('Invented content', 's1', 'Anything in the output that is not in the source resume: a job, '
                                           'employer, date, degree, certificate, skill or number. Zero tolerance.'),
    'changed_facts': ('Changed facts', 's1', 'A title, employer, date, number or qualification from the resume was '
                                             'changed.'),
    'skill_marked': ('Skill wrongly marked found or not found', 's2', 'A skill shown as found that is not in the '
                                                                      'resume, or shown as missing when it is.'),
    'missed_requirement': ('Missed requirement', 's2', 'A requirement in the job description was not picked up.'),
    'pdf_not_ats': ('PDF not ATS-readable', 's2', 'Text in the PDF cannot be selected or copied in order, or '
                                                  'sections come out scrambled.'),
    'match_score': ('Match % does not make sense', 's3', 'The match score does not fit the skills and '
                                                         'requirements shown.'),
    'layout_rules': ('Layout, length or region rules', 's3', 'Page count, section order or region rules (for '
                                                             'example no photo for the US) were not followed.'),
    'wording': ('Wording', 's4', 'Awkward, repeated or unclear wording that is still true to the resume.'),
}
STATUSES = {
    'new': 'New', 'accepted': 'Accepted', 'rejected': 'Rejected', 'fixed': 'Fixed', 'verified': 'Verified',
    'closed': 'Closed',
}
OPEN_STATUSES = ('new', 'accepted', 'fixed', 'verified')
RUN_RESULTS = {'pass': 'Pass', 'fail': 'Fail', 'blocked': 'Blocked'}

# (from, to) -> who may make the move. "triage" is the owner, "manage" the analyst.
MOVES = {
    ('new', 'accepted'): 'triage',
    ('new', 'rejected'): 'triage',
    ('accepted', 'rejected'): 'triage',
    ('accepted', 'fixed'): 'triage',
    ('fixed', 'verified'): 'manage',      # the analyst retested and it is fixed
    ('fixed', 'accepted'): 'manage',      # the retest failed: reopened
    ('verified', 'closed'): 'triage',
    ('rejected', 'closed'): 'triage',
    ('verified', 'accepted'): 'reopen',
    ('closed', 'accepted'): 'reopen',
    ('rejected', 'new'): 'reopen',        # new information after a rejection
}
NOTE_REQUIRED = {('new', 'rejected'), ('accepted', 'rejected'), ('fixed', 'accepted'), ('verified', 'accepted'),
                 ('closed', 'accepted'), ('rejected', 'new')}

MAX_SHOT_BYTES = 5 * 1024 * 1024
MAX_SHOTS_PER_FINDING = 5
SHOT_TYPES = {'png': ('image/png', '.png'), 'jpg': ('image/jpeg', '.jpg')}
# Test data must be made up: email addresses may only use reserved example domains.
EMAIL_RE = re.compile(r'[\w.+-]+@([\w-]+\.)+[\w-]+', re.I)
EXAMPLE_DOMAIN = re.compile(r'@(?:[\w-]+\.)*(example\.(?:com|org|net)|[\w-]+\.(?:test|example|invalid))$', re.I)


def case_ref(case: QaTestCase) -> str:
    return f'TC-{case.id}'


def finding_ref(finding: QaFinding) -> str:
    return f'QA-{finding.id}'


def case_track(case: QaTestCase) -> str:
    return CATEGORIES.get(case.category, ('software_qa',))[0]


def finding_track(finding: QaFinding) -> str:
    return 'ai_eval' if finding.kind == 'ai_quality' else 'software_qa'


# ── Guidelines ──────────────────────────────────────────────────────────────

def acknowledged(db: Session, user: User) -> bool:
    return db.query(QaGuidelineAck).filter(QaGuidelineAck.user_id == user.id,
                                           QaGuidelineAck.version == GUIDELINES_VERSION).first() is not None


def acknowledge(db: Session, user: User, version: int) -> None:
    if version != GUIDELINES_VERSION:
        raise ValueError('These guidelines have changed. Reload the page and read the current version.')
    if not acknowledged(db, user):
        db.add(QaGuidelineAck(user_id=user.id, version=GUIDELINES_VERSION))
        db.commit()


def _require_ack(db: Session, user: User) -> None:
    if not acknowledged(db, user):
        raise PermissionError('Read and accept the QA guidelines first.')


# ── Validation ──────────────────────────────────────────────────────────────

def _clean(text: str | None, limit: int) -> str | None:
    text = (text or '').strip()
    return text[:limit] if text else None


def _require(text: str | None, limit: int, what: str) -> str:
    value = _clean(text, limit)
    if not value:
        raise ValueError(f'{what} is required.')
    return value


def _check(value: str | None, allowed: dict, what: str) -> str:
    if value not in allowed:
        raise ValueError(f'Choose a valid {what}.')
    return value


def _made_up(text: str | None, what: str) -> None:
    """Guideline 1: test data is made up. Real-looking email addresses are refused."""
    for match in EMAIL_RE.finditer(text or ''):
        if not EXAMPLE_DOMAIN.search(match.group(0)):
            raise ValueError(f'{what} contains a real-looking email address. Test data must be made up: use an '
                             'address at example.com.')


# ── Test cases and runs ─────────────────────────────────────────────────────

CASE_FIELDS = ('title', 'category', 'area', 'regression', 'steps', 'input_resume', 'input_job', 'expected',
               'pass_rule')


def _case_values(values: dict) -> dict:
    out = {
        'title': _require(values.get('title'), 160, 'A title'),
        'category': _check(values.get('category'), CATEGORIES, 'focus'),
        'area': _check(values.get('area'), AREAS, 'area'),
        'regression': bool(values.get('regression')),
        'steps': _require(values.get('steps'), 4000, 'The steps'),
        'input_resume': _clean(values.get('input_resume'), 20000),
        'input_job': _clean(values.get('input_job'), 20000),
        'expected': _require(values.get('expected'), 4000, 'The expected result'),
        'pass_rule': _require(values.get('pass_rule'), 1000, 'The pass rule'),
    }
    _made_up(out['input_resume'], 'The test resume')
    _made_up(out['input_job'], 'The test job description')
    _made_up(out['steps'], 'The steps')
    return out


def create_case(db: Session, user: User, **values) -> QaTestCase:
    _require_ack(db, user)
    case = QaTestCase(**_case_values(values), created_by=user.id)
    db.add(case)
    db.commit()
    return case


def update_case(db: Session, user: User, case: QaTestCase, **changes) -> list[str]:
    _require_ack(db, user)
    if 'status' in changes:
        status = changes.pop('status')
        if status is not None:
            case.status = _check(status, {'active': 1, 'retired': 1}, 'status')
    merged = {f: changes.get(f, getattr(case, f)) for f in CASE_FIELDS}
    clean = _case_values(merged)
    changed = [f for f in CASE_FIELDS if f in changes and getattr(case, f) != clean[f]]
    for field in changed:
        setattr(case, field, clean[field])
    db.commit()
    return changed


def _previous_result(db: Session, case: QaTestCase) -> str | None:
    """The result of the case's last pass or fail run (blocked runs say nothing about the product)."""
    run = db.query(QaRun).filter(QaRun.case_id == case.id, QaRun.result != 'blocked') \
        .order_by(QaRun.run_at.desc(), QaRun.id.desc()).first()
    return run.result if run else None


def log_run(db: Session, user: User, case: QaTestCase, result: str, note: str | None = None,
            finding_id: int | None = None, score: int | None = None, response_seconds: float | None = None,
            build: str | None = None, checks: dict | None = None) -> QaRun:
    """Record one structured evaluation result.

    AI Evaluation runs that pass or fail carry a quality score (1-5) and may carry
    rubric checks and a response time. A run with a failed check cannot pass. A
    failure right after the case last passed is flagged as a regression.
    """
    _require_ack(db, user)
    if case.status != 'active':
        raise WorkflowError('This test case is retired. Make it active again before logging a run.')
    result = _check(result, RUN_RESULTS, 'result')
    note = _clean(note, 2000)
    if result != 'pass' and not note:
        raise ValueError('Say what went wrong in the note.')
    if finding_id is not None and not db.get(QaFinding, finding_id):
        raise LookupError('Finding not found.')
    checks = checks or {}
    ai = case_track(case) == 'ai_eval'
    if not ai and (score is not None or checks):
        raise ValueError('Quality scores and rubric checks are recorded on AI Evaluation cases only.')
    if result == 'blocked' and (score is not None or checks):
        raise ValueError('A blocked run did not produce output, so it has no score or checks.')
    if score is not None and not (isinstance(score, int) and 1 <= score <= MAX_SCORE):
        raise ValueError(f'The quality score is a whole number from 1 to {MAX_SCORE}.')
    if ai and result != 'blocked' and score is None:
        raise ValueError('Give the output a quality score from 1 to 5.')
    for key, verdict in checks.items():
        _check(key, RUBRIC, 'rubric check')
        _check(verdict, {'pass': 1, 'fail': 1}, 'check result')
    if result == 'pass' and 'fail' in checks.values():
        raise ValueError('A run with a failed rubric check cannot pass. Log it as a fail.')
    if response_seconds is not None:
        if result == 'blocked':
            raise ValueError('A blocked run has no response time.')
        if not 0 < response_seconds <= MAX_RESPONSE_SECONDS:
            raise ValueError(f'The response time is in seconds, above 0 and up to {MAX_RESPONSE_SECONDS}.')
        response_seconds = round(float(response_seconds), 2)
    regression = result == 'fail' and _previous_result(db, case) == 'pass'
    run = QaRun(case_id=case.id, result=result, note=note, finding_id=finding_id, run_by=user.id, score=score,
                response_seconds=response_seconds, build=_clean(build, 60), is_regression=regression)
    db.add(run)
    db.flush()
    for key, verdict in checks.items():
        db.add(QaRunCheck(run_id=run.id, check=key, passed=verdict == 'pass'))
    db.commit()
    return run


# ── Findings ────────────────────────────────────────────────────────────────

def _event(db: Session, finding: QaFinding, action: str, user_id: int | None, from_status: str | None = None,
           to_status: str | None = None, note: str | None = None):
    db.add(QaFindingEvent(finding_id=finding.id, action=action, user_id=user_id, from_status=from_status,
                          to_status=to_status, note=note))


def report(db: Session, user: User, kind: str, title: str, area: str, severity: str, steps: str, expected: str,
           actual: str, rubric: str | None = None, case_id: int | None = None) -> QaFinding:
    _require_ack(db, user)
    kind = _check(kind, KINDS, 'kind')
    area = _check(area, AREAS, 'area')
    if rubric:
        _check(rubric, RUBRIC, 'rubric check')
        severity = RUBRIC[rubric][1]          # the rubric sets the severity of an AI quality failure
        kind = 'ai_quality'
    severity = _check(severity, SEVERITIES, 'severity')
    if case_id is not None and not db.get(QaTestCase, case_id):
        raise LookupError('Test case not found.')
    values = {'steps': _require(steps, 4000, 'The steps'), 'expected': _require(expected, 4000, 'The expected result'),
              'actual': _require(actual, 4000, 'What actually happened')}
    for field, text in values.items():
        _made_up(text, 'The ' + {'steps': 'steps', 'expected': 'expected result', 'actual': 'actual result'}[field])
    finding = QaFinding(kind=kind, title=_require(title, 160, 'A title'), area=area, severity=severity,
                        rubric=rubric or None, case_id=case_id, reported_by=user.id, **values)
    db.add(finding)
    db.flush()
    _event(db, finding, 'reported', user.id, to_status='new')
    db.commit()
    return finding


def move(db: Session, user: User, finding: QaFinding, to: str, note: str | None, can_triage: bool,
         can_manage: bool, severity: str | None = None) -> None:
    to = _check(to, STATUSES, 'status')
    key = (finding.status, to)
    who = MOVES.get(key)
    if who is None:
        raise WorkflowError(f'A finding cannot go from {STATUSES[finding.status]} to {STATUSES[to]}.')
    if who == 'triage' and not can_triage:
        raise PermissionError('Only the founder can make this decision.')
    if who == 'manage' and not can_manage:
        raise PermissionError('Only the QA analyst can record a retest.')
    if who == 'reopen' and not (can_triage or can_manage):
        raise PermissionError('You cannot reopen findings.')
    if can_manage and not can_triage:
        _require_ack(db, user)
    note = _clean(note, 1000)
    if key in NOTE_REQUIRED and not note:
        raise ValueError('Add a note saying why.' if to != 'rejected' else 'A rejected finding needs a reason.')
    if severity is not None and severity != finding.severity:
        if not can_triage:
            raise PermissionError('Only the founder can change the severity.')
        severity = _check(severity, SEVERITIES, 'severity')
        _event(db, finding, 'severity', user.id, note=f'{finding.severity} -> {severity}')
        finding.severity = severity
    previous = finding.status
    finding.status = to
    finding.status_changed_at = datetime.utcnow()
    if who == 'triage':
        finding.triaged_by = user.id
        if note:
            finding.decision_note = note
    _event(db, finding, 'status', user.id, previous, to, note)
    db.commit()


def add_note(db: Session, user: User, finding: QaFinding, note: str) -> None:
    _event(db, finding, 'note', user.id, note=_require(note, 1000, 'A note'))
    finding.updated_at = datetime.utcnow()
    db.commit()


# ── Screenshots ─────────────────────────────────────────────────────────────

def _image_type(raw: bytes) -> str | None:
    if raw.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'png'
    if raw.startswith(b'\xff\xd8\xff'):
        return 'jpg'
    return None


def _safe_name(name: str | None, kind: str) -> str:
    base = os.path.basename((name or '').replace('\\', '/'))
    stem = re.sub(r'[^\w.\- ()]+', '_', os.path.splitext(base)[0]).strip(' ._') or 'screenshot'
    return f'{stem[:150]}{SHOT_TYPES[kind][1]}'


def add_screenshot(db: Session, user: User, finding: QaFinding, filename: str | None, raw: bytes) -> QaFindingFile:
    _require_ack(db, user)
    if not raw:
        raise ValueError('The file is empty.')
    if len(raw) > MAX_SHOT_BYTES:
        raise ValueError('Screenshots can be up to 5 MB.')
    kind = _image_type(raw)
    if not kind:
        raise ValueError('Only PNG and JPG screenshots can be attached.')
    if db.query(QaFindingFile).filter(QaFindingFile.finding_id == finding.id).count() >= MAX_SHOTS_PER_FINDING:
        raise ValueError(f'A finding can hold up to {MAX_SHOTS_PER_FINDING} screenshots.')
    digest = hashlib.sha256(raw).hexdigest()
    record = QaFindingFile(finding_id=finding.id, filename=_safe_name(filename, kind),
                           content_type=SHOT_TYPES[kind][0], size_bytes=len(raw), sha256=digest, uploaded_by=user.id)
    key = None
    if storage.s3_enabled():
        key = f'qa/findings/{finding.id}/{uuid.uuid4().hex}{SHOT_TYPES[kind][1]}'
        extra = {'ServerSideEncryption': 'aws:kms'}
        if os.getenv('RESUME_S3_KMS_KEY_ID'):
            extra['SSEKMSKeyId'] = os.getenv('RESUME_S3_KMS_KEY_ID')
        storage.client().put_object(Bucket=storage._bucket(), Key=key, Body=raw, ContentType=record.content_type,
                                    ChecksumAlgorithm='SHA256', Metadata={'sha256': digest}, **extra)
        record.storage_key = key
    else:
        record.content = raw
    try:
        db.add(record)
        db.flush()
        _event(db, finding, 'screenshot', user.id, note=record.filename)
        db.commit()
    except Exception:
        db.rollback()
        storage.delete_object(key)
        raise
    return record


def read_screenshot(record: QaFindingFile) -> bytes:
    if record.storage_key:
        body = storage.client().get_object(Bucket=storage._bucket(), Key=record.storage_key)['Body'].read()
    else:
        body = record.content or b''
    if hashlib.sha256(body).hexdigest() != record.sha256:
        logger.error('qa_file_integrity_mismatch file_id=%s', record.id)
        raise storage.StorageIntegrityError('This screenshot failed its integrity check.')
    return body


# ── Views ───────────────────────────────────────────────────────────────────

def _names(db: Session, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    return {u.id: (u.full_name or 'Team member') for u in db.query(User).filter(User.id.in_(ids))} if ids else {}


def _iso(value):
    return value.isoformat() if value else None


def case_view(case: QaTestCase, last_run: QaRun | None, names: dict) -> dict:
    return {'id': case.id, 'ref': case_ref(case), 'title': case.title, 'track': case_track(case),
            'category': case.category, 'regression': bool(case.regression), 'area': case.area, 'steps': case.steps,
            'input_resume': case.input_resume, 'input_job': case.input_job, 'expected': case.expected,
            'pass_rule': case.pass_rule, 'status': case.status, 'created_by': names.get(case.created_by),
            'updated_at': _iso(case.updated_at),
            'last_run': ({'result': last_run.result, 'at': _iso(last_run.run_at), 'by': names.get(last_run.run_by)}
                         if last_run else None)}


def run_view(run: QaRun, cases: dict, names: dict, checks: dict | None = None) -> dict:
    case = cases.get(run.case_id)
    return {'id': run.id, 'case_id': run.case_id, 'case_ref': case_ref(case) if case else None,
            'case_title': case.title if case else None, 'track': case_track(case) if case else None,
            'category': case.category if case else None, 'result': run.result, 'note': run.note,
            'score': run.score, 'response_seconds': run.response_seconds, 'build': run.build,
            'is_regression': bool(run.is_regression), 'checks': (checks or {}).get(run.id, {}),
            'finding_id': run.finding_id, 'by': names.get(run.run_by), 'at': _iso(run.run_at)}


def finding_view(finding: QaFinding, names: dict, shots: int = 0) -> dict:
    return {'id': finding.id, 'ref': finding_ref(finding), 'track': finding_track(finding), 'kind': finding.kind,
            'title': finding.title,
            'area': finding.area, 'severity': finding.severity, 'rubric': finding.rubric, 'status': finding.status,
            'case_id': finding.case_id, 'reported_by': names.get(finding.reported_by),
            'decision_note': finding.decision_note, 'screenshots': shots,
            'created_at': _iso(finding.created_at), 'status_changed_at': _iso(finding.status_changed_at)}


def detail(db: Session, finding: QaFinding) -> dict:
    events = db.query(QaFindingEvent).filter(QaFindingEvent.finding_id == finding.id) \
        .order_by(QaFindingEvent.at, QaFindingEvent.id).all()
    files = db.query(QaFindingFile).filter(QaFindingFile.finding_id == finding.id) \
        .order_by(QaFindingFile.uploaded_at).all()
    names = _names(db, [finding.reported_by, finding.triaged_by, *(e.user_id for e in events),
                        *(f.uploaded_by for f in files)])
    return {**finding_view(finding, names, len(files)), 'steps': finding.steps, 'expected': finding.expected,
            'actual': finding.actual, 'triaged_by': names.get(finding.triaged_by),
            'files': [{'id': f.id, 'filename': f.filename, 'size_bytes': f.size_bytes,
                       'uploaded_by': names.get(f.uploaded_by), 'uploaded_at': _iso(f.uploaded_at)} for f in files],
            'history': [{'action': e.action, 'from': e.from_status, 'to': e.to_status, 'note': e.note,
                         'by': names.get(e.user_id), 'at': _iso(e.at)} for e in events]}


def _month_bounds(month: date) -> tuple[datetime, datetime]:
    start = datetime(month.year, month.month, 1)
    end = datetime(month.year + (month.month == 12), month.month % 12 + 1, 1)
    return start, end


def summary(db: Session, month: date) -> dict:
    """Monthly QA summary: counts only."""
    start, end = _month_bounds(month)
    reported = dict(db.query(QaFinding.severity, func.count(QaFinding.id))
                    .filter(QaFinding.created_at >= start, QaFinding.created_at < end)
                    .group_by(QaFinding.severity).all())
    moved = dict(db.query(QaFindingEvent.to_status, func.count(QaFindingEvent.id))
                 .filter(QaFindingEvent.action == 'status', QaFindingEvent.at >= start, QaFindingEvent.at < end)
                 .group_by(QaFindingEvent.to_status).all())
    reopened = db.query(func.count(QaFindingEvent.id)).filter(
        QaFindingEvent.action == 'status', QaFindingEvent.at >= start, QaFindingEvent.at < end,
        QaFindingEvent.from_status.in_(('fixed', 'verified', 'closed')),
        QaFindingEvent.to_status == 'accepted').scalar() or 0
    open_now = dict(db.query(QaFinding.severity, func.count(QaFinding.id))
                    .filter(QaFinding.status.in_(OPEN_STATUSES)).group_by(QaFinding.severity).all())
    runs = dict(db.query(QaRun.result, func.count(QaRun.id))
                .filter(QaRun.run_at >= start, QaRun.run_at < end).group_by(QaRun.result).all())
    by_kind = dict(db.query(QaFinding.kind, func.count(QaFinding.id))
                   .filter(QaFinding.created_at >= start, QaFinding.created_at < end)
                   .group_by(QaFinding.kind).all())
    by_rubric = dict(db.query(QaFinding.rubric, func.count(QaFinding.id))
                     .filter(QaFinding.created_at >= start, QaFinding.created_at < end, QaFinding.rubric.isnot(None))
                     .group_by(QaFinding.rubric).all())
    total_runs = sum(runs.values())
    return {
        'month': start.strftime('%Y-%m'),
        'findings_reported': {s: reported.get(s, 0) for s in SEVERITIES},
        'findings_reported_total': sum(reported.values()),
        'by_kind': {k: by_kind.get(k, 0) for k in KINDS},
        'rubric_failures': {k: by_rubric.get(k, 0) for k in RUBRIC},
        'decisions': {s: moved.get(s, 0) for s in ('accepted', 'rejected', 'fixed', 'verified', 'closed')},
        'reopened': reopened,
        'open_by_severity': {s: open_now.get(s, 0) for s in SEVERITIES},
        'runs': {r: runs.get(r, 0) for r in RUN_RESULTS},
        'runs_total': total_runs,
        'pass_rate': round(runs.get('pass', 0) * 100 / total_runs) if total_runs else None,
    }


# ── Metrics and reporting ───────────────────────────────────────────────────

def _pct(part: int, whole: int) -> float | None:
    return round(part * 100 / whole, 1) if whole else None


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    values = sorted(values)
    mid = len(values) // 2
    return round(values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2, 1)


def _run_stats(runs: list[QaRun], cases: dict) -> dict:
    decided = [r for r in runs if r.result != 'blocked']
    passed = sum(r.result == 'pass' for r in decided)
    by_category = {}
    for key, (track, _label, _meaning) in CATEGORIES.items():
        rows = [r for r in decided if cases[r.case_id].category == key]
        by_category[key] = {'runs': len(rows), 'passed': sum(r.result == 'pass' for r in rows),
                            'pass_rate': _pct(sum(r.result == 'pass' for r in rows), len(rows))}
    return {'runs': len(runs), 'blocked': len(runs) - len(decided), 'passed': passed,
            'failed': len(decided) - passed, 'pass_rate': _pct(passed, len(decided)),
            'regressions': sum(bool(r.is_regression) for r in runs), 'by_category': by_category}


def metrics(db: Session, month: date) -> dict:
    """Measured performance of both tracks for one month, from logged runs and findings only.

    - pass rate: passed / (passed + failed); blocked runs are left out.
    - hallucination rate: runs that failed the invented-content or changed-facts
      check / runs where either check was recorded.
    - consistency: AI cases run 2+ times this month whose results all match and
      whose scores are within 1 point / AI cases run 2+ times.
    - time to fix: median days from report to the first time a finding was marked
      fixed, for findings first fixed this month.
    - reopen rate: findings reopened after a fix / findings marked fixed, this month.
    """
    start, end = _month_bounds(month)
    cases = {c.id: c for c in db.query(QaTestCase).all()}
    runs = db.query(QaRun).filter(QaRun.run_at >= start, QaRun.run_at < end) \
        .order_by(QaRun.run_at, QaRun.id).all()
    checks = db.query(QaRunCheck).filter(QaRunCheck.run_id.in_([r.id for r in runs])).all() if runs else []
    by_track = {t: [r for r in runs if case_track(cases[r.case_id]) == t] for t in TRACKS}
    out = {'month': start.strftime('%Y-%m')}

    # AI Evaluation
    ai_runs = by_track['ai_eval']
    ai_ids = {r.id for r in ai_runs}
    ai_checks = [c for c in checks if c.run_id in ai_ids]
    scored = [r.score for r in ai_runs if r.score is not None]
    timed = [r.response_seconds for r in ai_runs if r.response_seconds is not None]
    halluc_runs, halluc_failed = set(), set()
    for c in ai_checks:
        if c.check in HALLUCINATION_CHECKS:
            halluc_runs.add(c.run_id)
            if not c.passed:
                halluc_failed.add(c.run_id)
    repeated: dict[int, list[QaRun]] = {}
    for r in ai_runs:
        if r.result != 'blocked':
            repeated.setdefault(r.case_id, []).append(r)
    repeated = {k: v for k, v in repeated.items() if len(v) >= 2}
    consistent = 0
    for rows in repeated.values():
        scores = [r.score for r in rows if r.score is not None]
        if len({r.result for r in rows}) == 1 and (not scores or max(scores) - min(scores) <= 1):
            consistent += 1
    out['ai_eval'] = {
        **_run_stats(ai_runs, cases),
        'avg_score': round(sum(scored) / len(scored), 2) if scored else None, 'scored_runs': len(scored),
        'score_spread': {str(n): scored.count(n) for n in range(1, MAX_SCORE + 1)},
        'hallucination_rate': _pct(len(halluc_failed), len(halluc_runs)), 'hallucination_runs': len(halluc_runs),
        'hallucinations': len(halluc_failed),
        'consistency': _pct(consistent, len(repeated)), 'consistency_cases': len(repeated),
        'avg_response_seconds': round(sum(timed) / len(timed), 1) if timed else None,
        'median_response_seconds': _median(timed),
        'max_response_seconds': round(max(timed), 1) if timed else None, 'timed_runs': len(timed),
        'checks': {k: {'recorded': sum(c.check == k for c in ai_checks),
                       'failed': sum(c.check == k and not c.passed for c in ai_checks),
                       'fail_rate': _pct(sum(c.check == k and not c.passed for c in ai_checks),
                                         sum(c.check == k for c in ai_checks))} for k in RUBRIC},
    }
    out['software_qa'] = _run_stats(by_track['software_qa'], cases)

    # Issue tracking, per track
    findings = {f.id: f for f in db.query(QaFinding).all()}
    events = db.query(QaFindingEvent).filter(QaFindingEvent.action == 'status') \
        .order_by(QaFindingEvent.at, QaFindingEvent.id).all()
    first_fixed: dict[int, datetime] = {}
    for e in events:
        if e.to_status == 'fixed' and e.finding_id not in first_fixed:
            first_fixed[e.finding_id] = e.at
    month_events = [e for e in events if start <= e.at < end]
    for track in TRACKS:
        mine = {i for i, f in findings.items() if finding_track(f) == track}
        reported = [f for i, f in findings.items() if i in mine and start <= f.created_at < end]
        fixed_now = [e for e in month_events if e.finding_id in mine and e.to_status == 'fixed']
        reopened = [e for e in month_events if e.finding_id in mine and e.to_status == 'accepted'
                    and e.from_status in ('fixed', 'verified', 'closed')]
        days = [(at - findings[i].created_at).total_seconds() / 86400 for i, at in first_fixed.items()
                if i in mine and start <= at < end]
        out[track].update({
            'findings_reported': len(reported),
            'reported_by_severity': {s: sum(f.severity == s for f in reported) for s in SEVERITIES},
            'open_by_severity': {s: sum(findings[i].severity == s and findings[i].status in OPEN_STATUSES
                                        for i in mine) for s in SEVERITIES},
            'fixed': len(fixed_now), 'reopened': len(reopened), 'reopen_rate': _pct(len(reopened), len(fixed_now)),
            'median_days_to_fix': _median(days),
        })
    suite = [c for c in cases.values() if c.regression and c.status == 'active']
    latest: dict[int, str] = {}
    for r in runs:
        if r.result != 'blocked':
            latest[r.case_id] = r.result
    out['regression_suite'] = {'cases': len(suite), 'run_this_month': sum(c.id in latest for c in suite),
                               'passing': sum(latest.get(c.id) == 'pass' for c in suite)}
    return out


def _shift(month: date, back: int) -> date:
    index = month.year * 12 + month.month - 1 - back
    return date(index // 12, index % 12 + 1, 1)


def trend(db: Session, month: date, months: int = TREND_MONTHS) -> list[dict]:
    """The headline numbers for the last ``months`` months, oldest first."""
    rows = []
    for back in range(months - 1, -1, -1):
        m = metrics(db, _shift(month, back))
        ai, qa = m['ai_eval'], m['software_qa']
        rows.append({'month': m['month'], 'ai_runs': ai['runs'], 'ai_pass_rate': ai['pass_rate'],
                     'avg_score': ai['avg_score'], 'hallucination_rate': ai['hallucination_rate'],
                     'consistency': ai['consistency'], 'avg_response_seconds': ai['avg_response_seconds'],
                     'qa_runs': qa['runs'], 'qa_pass_rate': qa['pass_rate'],
                     'regressions': ai['regressions'] + qa['regressions'],
                     'findings_reported': ai['findings_reported'] + qa['findings_reported'],
                     'median_days_to_fix': _median([v for v in (ai['median_days_to_fix'],
                                                               qa['median_days_to_fix']) if v is not None])})
    return rows


def report_csv(db: Session, month: date) -> str:
    """The monthly report as CSV: counts and rates only, no test data or names."""
    import csv
    import io
    m = metrics(db, month)
    buf = io.StringIO()
    out = csv.writer(buf)
    out.writerow(['month', 'track', 'metric', 'value'])

    def row(track, metric, value):
        out.writerow([m['month'], track, metric, '' if value is None else value])

    for track, label in (('ai_eval', 'AI Evaluation'), ('software_qa', 'Software QA')):
        data = m[track]
        for key in ('runs', 'passed', 'failed', 'blocked', 'pass_rate', 'regressions'):
            row(label, key, data[key])
        if track == 'ai_eval':
            for key in ('avg_score', 'hallucination_rate', 'hallucinations', 'hallucination_runs', 'consistency',
                        'consistency_cases', 'avg_response_seconds', 'median_response_seconds',
                        'max_response_seconds'):
                row(label, key, data[key])
            for key, value in data['checks'].items():
                row(label, f'check_failed:{key}', value['failed'])
                row(label, f'check_recorded:{key}', value['recorded'])
        for key, value in data['by_category'].items():
            if CATEGORIES[key][0] == track:
                row(label, f'runs:{key}', value['runs'])
                row(label, f'pass_rate:{key}', value['pass_rate'])
        for key in ('findings_reported', 'fixed', 'reopened', 'reopen_rate', 'median_days_to_fix'):
            row(label, key, data[key])
        for sev, count in data['open_by_severity'].items():
            row(label, f'open:{sev}', count)
    for key, value in m['regression_suite'].items():
        row('Regression suite', key, value)
    for t in trend(db, month):
        for key, value in t.items():
            if key != 'month':
                out.writerow([t['month'], 'Trend', key, '' if value is None else value])
    return buf.getvalue()


def reference() -> dict:
    return {
        'guidelines_version': GUIDELINES_VERSION,
        'guidelines': [{'title': t, 'text': x} for t, x in GUIDELINES],
        'rhythm': [{'when': w, 'what': x} for w, x in RHYTHM],
        'areas': AREAS, 'kinds': KINDS, 'statuses': STATUSES, 'run_results': RUN_RESULTS,
        'tracks': {k: {'label': v[0], 'meaning': v[1]} for k, v in TRACKS.items()},
        'categories': {k: {'track': v[0], 'label': v[1], 'meaning': v[2]} for k, v in CATEGORIES.items()},
        'structure': [{'title': t, 'text': x} for t, x in STRUCTURE], 'max_score': MAX_SCORE,
        'severities': {k: {'label': v[0], 'meaning': v[1]} for k, v in SEVERITIES.items()},
        'rubric': {k: {'label': v[0], 'severity': v[1], 'meaning': v[2]} for k, v in RUBRIC.items()},
    }


def overview(db: Session, today: date) -> dict:
    cases = db.query(QaTestCase).order_by(QaTestCase.status, QaTestCase.area, QaTestCase.id).all()
    last_runs: dict[int, QaRun] = {}
    for run in db.query(QaRun).order_by(QaRun.run_at, QaRun.id).all():
        last_runs[run.case_id] = run
    recent = db.query(QaRun).order_by(QaRun.run_at.desc(), QaRun.id.desc()).limit(50).all()
    findings = db.query(QaFinding).order_by(QaFinding.created_at.desc(), QaFinding.id.desc()).all()
    shots = dict(db.query(QaFindingFile.finding_id, func.count(QaFindingFile.id))
                 .group_by(QaFindingFile.finding_id).all())
    names = _names(db, [*(c.created_by for c in cases), *(r.run_by for r in last_runs.values()),
                        *(r.run_by for r in recent), *(f.reported_by for f in findings)])
    case_map = {c.id: c for c in cases}
    checks: dict[int, dict] = {}
    if recent:
        for c in db.query(QaRunCheck).filter(QaRunCheck.run_id.in_([r.id for r in recent])):
            checks.setdefault(c.run_id, {})[c.check] = 'pass' if c.passed else 'fail'
    return {
        'cases': [case_view(c, last_runs.get(c.id), names) for c in cases],
        'runs': [run_view(r, case_map, names, checks) for r in recent],
        'findings': [finding_view(f, names, shots.get(f.id, 0)) for f in findings],
        'summary': summary(db, today),
        'metrics': metrics(db, today),
        'trend': trend(db, today),
    }
