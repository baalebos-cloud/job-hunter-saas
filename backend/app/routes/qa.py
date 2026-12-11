"""Team console: AI Evaluation & QA (see services/qa.py).

``qa:read`` reads the tab. ``qa:manage`` writes test cases, logs runs, reports
findings and retests fixes, after accepting the guidelines. ``qa:triage``
(the founder) accepts, rejects, marks fixed and closes. Audit entries carry ids,
statuses and severities only, never the test data itself.
"""
from datetime import date, datetime
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.roles import has_permission, require_console
from backend.app.models.qa import QaFinding, QaFindingFile, QaTestCase
from backend.app.services import qa as svc
from backend.app.services.audit import record_event
from backend.app.services.resume_storage import StorageIntegrityError

router = APIRouter(tags=['QA'])
read = require_console('qa:read')
manage = require_console('qa:manage')


class AckIn(BaseModel):
    version: int


class CaseIn(BaseModel):
    title: str = Field(..., max_length=160)
    category: str = Field(..., max_length=20)
    area: str = Field(..., max_length=20)
    regression: bool = False
    steps: str = Field(..., max_length=4000)
    input_resume: str | None = Field(None, max_length=20000)
    input_job: str | None = Field(None, max_length=20000)
    expected: str = Field(..., max_length=4000)
    pass_rule: str = Field(..., max_length=1000)


class CasePatch(BaseModel):
    title: str | None = Field(None, max_length=160)
    category: str | None = Field(None, max_length=20)
    area: str | None = Field(None, max_length=20)
    regression: bool | None = None
    steps: str | None = Field(None, max_length=4000)
    input_resume: str | None = Field(None, max_length=20000)
    input_job: str | None = Field(None, max_length=20000)
    expected: str | None = Field(None, max_length=4000)
    pass_rule: str | None = Field(None, max_length=1000)
    status: str | None = Field(None, max_length=10)


class RunIn(BaseModel):
    result: str = Field(..., max_length=8)
    note: str | None = Field(None, max_length=2000)
    finding_id: int | None = None
    score: int | None = None
    response_seconds: float | None = None
    build: str | None = Field(None, max_length=60)
    checks: dict[str, str] | None = Field(None, max_length=len(svc.RUBRIC))


class FindingIn(BaseModel):
    kind: str = Field(..., max_length=12)
    title: str = Field(..., max_length=160)
    area: str = Field(..., max_length=20)
    severity: str = Field(..., max_length=2)
    rubric: str | None = Field(None, max_length=24)
    steps: str = Field(..., max_length=4000)
    expected: str = Field(..., max_length=4000)
    actual: str = Field(..., max_length=4000)
    case_id: int | None = None


class MoveIn(BaseModel):
    to: str = Field(..., max_length=10)
    note: str | None = Field(None, max_length=1000)
    severity: str | None = Field(None, max_length=2)


class NoteIn(BaseModel):
    note: str = Field(..., max_length=1000)


def _run(fn, db: Session):
    try:
        return fn()
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(403, str(exc)) from exc
    except (LookupError, ValueError, svc.WorkflowError) as exc:
        db.rollback()
        code = 404 if isinstance(exc, LookupError) else 409 if isinstance(exc, svc.WorkflowError) else 422
        raise HTTPException(code, str(exc)) from exc


def _audit(request: Request, user, action: str, **details):
    record_event(f'qa.{action}', actor=user, trace_id=getattr(request.state, 'trace_id', None), details=details)


def _case(db: Session, case_id: int) -> QaTestCase:
    case = db.get(QaTestCase, case_id)
    if not case:
        raise HTTPException(404, 'Test case not found.')
    return case


def _finding(db: Session, finding_id: int) -> QaFinding:
    finding = db.get(QaFinding, finding_id)
    if not finding:
        raise HTTPException(404, 'Finding not found.')
    return finding


def _today() -> date:
    return datetime.utcnow().date()


def _payload(db: Session, user) -> dict:
    return {**svc.reference(), **svc.overview(db, _today()), 'acknowledged': svc.acknowledged(db, user),
            'can_manage': has_permission(db, user, 'qa:manage'), 'can_triage': has_permission(db, user, 'qa:triage')}


@router.get('')
def overview(db: Session = Depends(get_db), user=Depends(read)):
    return _payload(db, user)


@router.post('/guidelines/ack')
def acknowledge(body: AckIn, request: Request, db: Session = Depends(get_db), user=Depends(read)):
    _run(lambda: svc.acknowledge(db, user, body.version), db)
    _audit(request, user, 'guidelines_accepted', version=body.version)
    return _payload(db, user)


@router.get('/summary')
def monthly_summary(month: str = Query(..., pattern=r'^\d{4}-(0[1-9]|1[0-2])$'), db: Session = Depends(get_db),
                    user=Depends(read)):
    return svc.summary(db, _month(month))


MONTH = r'^\d{4}-(0[1-9]|1[0-2])$'


def _month(month: str) -> date:
    year, mon = (int(x) for x in month.split('-'))
    return date(year, mon, 1)


@router.get('/metrics')
def metrics(month: str = Query(..., pattern=MONTH), db: Session = Depends(get_db), user=Depends(read)):
    day = _month(month)
    return {'metrics': svc.metrics(db, day), 'trend': svc.trend(db, day)}


@router.get('/report.csv')
def report_csv(request: Request, month: str = Query(..., pattern=MONTH), db: Session = Depends(get_db),
               user=Depends(read)):
    body = svc.report_csv(db, _month(month))
    _audit(request, user, 'report_downloaded', month=month)
    return PlainTextResponse(body, media_type='text/csv', headers={
        'Content-Disposition': f'attachment; filename="baalebos-qa-report-{month}.csv"',
        'Cache-Control': 'private, no-store'})


@router.post('/cases', status_code=201)
def add_case(body: CaseIn, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    case = _run(lambda: svc.create_case(db, user, **body.model_dump()), db)
    _audit(request, user, 'case_added', case_id=case.id, area=case.area)
    return _payload(db, user)


@router.patch('/cases/{case_id}')
def edit_case(case_id: int, body: CasePatch, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    case = _case(db, case_id)
    changed = _run(lambda: svc.update_case(db, user, case, **body.model_dump(exclude_unset=True)), db)
    _audit(request, user, 'case_updated', case_id=case.id, fields=changed, status=case.status)
    return _payload(db, user)


@router.post('/cases/{case_id}/runs', status_code=201)
def log_run(case_id: int, body: RunIn, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    case = _case(db, case_id)
    run = _run(lambda: svc.log_run(db, user, case, body.result, body.note, body.finding_id, body.score,
                                   body.response_seconds, body.build, body.checks), db)
    _audit(request, user, 'run_logged', case_id=case.id, run_id=run.id, result=run.result,
           regression=run.is_regression)
    return _payload(db, user)


@router.post('/findings', status_code=201)
def report(body: FindingIn, request: Request, db: Session = Depends(get_db), user=Depends(manage)):
    finding = _run(lambda: svc.report(db, user, **body.model_dump()), db)
    _audit(request, user, 'finding_reported', finding_id=finding.id, kind=finding.kind, severity=finding.severity)
    return svc.detail(db, finding)


@router.get('/findings/{finding_id}')
def finding_detail(finding_id: int, db: Session = Depends(get_db), user=Depends(read)):
    return svc.detail(db, _finding(db, finding_id))


@router.post('/findings/{finding_id}/status')
def move(finding_id: int, body: MoveIn, request: Request, db: Session = Depends(get_db), user=Depends(read)):
    finding = _finding(db, finding_id)
    before = finding.status
    _run(lambda: svc.move(db, user, finding, body.to, body.note, has_permission(db, user, 'qa:triage'),
                          has_permission(db, user, 'qa:manage'), body.severity), db)
    _audit(request, user, 'finding_moved', finding_id=finding.id, **{'from': before, 'to': finding.status},
           severity=finding.severity)
    return svc.detail(db, finding)


@router.post('/findings/{finding_id}/notes')
def add_note(finding_id: int, body: NoteIn, request: Request, db: Session = Depends(get_db), user=Depends(read)):
    finding = _finding(db, finding_id)
    if not (has_permission(db, user, 'qa:manage') or has_permission(db, user, 'qa:triage')):
        raise HTTPException(403, 'You cannot add notes to findings.')
    _run(lambda: svc.add_note(db, user, finding, body.note), db)
    _audit(request, user, 'finding_note', finding_id=finding.id)
    return svc.detail(db, finding)


@router.post('/findings/{finding_id}/screenshots', status_code=201)
async def upload_screenshot(finding_id: int, request: Request, file: UploadFile = File(...),
                            db: Session = Depends(get_db), user=Depends(manage)):
    finding = _finding(db, finding_id)
    raw = await file.read(svc.MAX_SHOT_BYTES + 1)
    record = _run(lambda: svc.add_screenshot(db, user, finding, file.filename, raw), db)
    _audit(request, user, 'screenshot_added', finding_id=finding.id, file_id=record.id, size=record.size_bytes)
    return svc.detail(db, finding)


@router.get('/findings/{finding_id}/screenshots/{file_id}')
def screenshot(finding_id: int, file_id: int, db: Session = Depends(get_db), user=Depends(read)):
    record = db.get(QaFindingFile, file_id)
    if not record or record.finding_id != finding_id:
        raise HTTPException(404, 'Screenshot not found.')
    try:
        body = svc.read_screenshot(record)
    except StorageIntegrityError as exc:
        raise HTTPException(500, str(exc)) from exc
    return Response(body, media_type=record.content_type, headers={
        'Content-Disposition': f"inline; filename*=UTF-8''{quote(record.filename)}",
        'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})
