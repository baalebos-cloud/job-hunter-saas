"""Company settings (departments, offices, the default interview plan) and each job's interview plan.

Everyone in the company can read them; Admins change company settings; Admins
and Recruiters change a job's plan.
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models.company import DEFAULT_STAGES, EMPLOYMENT_TYPES, Department, Office
from backend.app.models.job import Job
from backend.app.services.audit import record_event
from backend.app.services.job_plan import FIRST, LAST, clean_names, company_middle, ensure_plan, save_plan
from backend.app.services.workspace import Member, job_for, member_for, require_permission

router = APIRouter(tags=['Employer workspace'])
MAX_PER_COMPANY = 100


class NameBody(BaseModel):
    name: str = Field(..., max_length=80)
    country: str | None = Field(None, max_length=80)


class StageNames(BaseModel):
    stages: list[str] = Field(default_factory=list, max_length=20)


class PlanBody(BaseModel):
    stages: list[dict] = Field(default_factory=list, max_length=20)   # [{id?, name}] for the middle stages


def _name(value: str) -> str:
    name = ' '.join((value or '').split())
    if not name:
        raise HTTPException(400, 'Enter a name.')
    return name


def _settings(db: Session, member: Member) -> dict:
    cid = member.company.id
    return {
        'departments': [{'id': d.id, 'name': d.name} for d in
                        db.query(Department).filter(Department.company_id == cid).order_by(Department.name)],
        'offices': [{'id': o.id, 'name': o.name, 'country': o.country} for o in
                    db.query(Office).filter(Office.company_id == cid).order_by(Office.name)],
        'default_stages': [FIRST, *company_middle(member.company), LAST],
        'fixed_stages': [FIRST, LAST],
        'employment_types': list(EMPLOYMENT_TYPES),
        'can_manage': member.can('manage_team'),
    }


@router.get('/company/settings')
def company_settings(db: Session = Depends(get_db), member: Member = Depends(member_for)):
    return _settings(db, member)


def _add(db: Session, member: Member, model, body: NameBody, request: Request, kind: str):
    name = _name(body.name)
    rows = db.query(model).filter(model.company_id == member.company.id)
    if rows.count() >= MAX_PER_COMPANY:
        raise HTTPException(400, f'A company can have at most {MAX_PER_COMPANY} {kind}s.')
    if any(r.name.lower() == name.lower() for r in rows):
        raise HTTPException(409, f'“{name}” is already one of your {kind}s.')
    row = model(company_id=member.company.id, name=name)
    if model is Office:
        row.country = ' '.join((body.country or '').split()) or None
    db.add(row)
    db.commit()
    record_event(f'company.{kind}_add', actor=member.user, trace_id=getattr(request.state, 'trace_id', None),
                 details={'company_id': member.company.id, 'id': row.id})
    return _settings(db, member)


def _remove(db: Session, member: Member, model, row_id: int, request: Request, kind: str):
    row = db.query(model).filter(model.id == row_id, model.company_id == member.company.id).first()
    if not row:
        raise HTTPException(404, f'That {kind} was not found.')
    column = Job.department_id if model is Department else Job.office_id
    # Jobs keep everything else; they just no longer show this department or office.
    db.query(Job).filter(column == row.id).update({column: None}, synchronize_session=False)
    db.delete(row)
    db.commit()
    record_event(f'company.{kind}_remove', actor=member.user, trace_id=getattr(request.state, 'trace_id', None),
                 details={'company_id': member.company.id, 'id': row_id})
    return _settings(db, member)


@router.post('/company/departments')
def add_department(body: NameBody, request: Request, db: Session = Depends(get_db),
                   member: Member = Depends(require_permission('manage_team'))):
    return _add(db, member, Department, body, request, 'department')


@router.delete('/company/departments/{row_id}')
def remove_department(row_id: int, request: Request, db: Session = Depends(get_db),
                      member: Member = Depends(require_permission('manage_team'))):
    return _remove(db, member, Department, row_id, request, 'department')


@router.post('/company/offices')
def add_office(body: NameBody, request: Request, db: Session = Depends(get_db),
               member: Member = Depends(require_permission('manage_team'))):
    return _add(db, member, Office, body, request, 'office')


@router.delete('/company/offices/{row_id}')
def remove_office(row_id: int, request: Request, db: Session = Depends(get_db),
                  member: Member = Depends(require_permission('manage_team'))):
    return _remove(db, member, Office, row_id, request, 'office')


@router.put('/company/default-stages')
def set_default_stages(body: StageNames, request: Request, db: Session = Depends(get_db),
                       member: Member = Depends(require_permission('manage_team'))):
    """The middle stages new jobs start with. Existing jobs keep their own plans."""
    middle = clean_names(body.stages)
    member.company.default_stages = middle if middle != DEFAULT_STAGES[1:-1] else None
    db.commit()
    record_event('company.default_stages', actor=member.user, trace_id=getattr(request.state, 'trace_id', None),
                 details={'company_id': member.company.id, 'stages': len(middle) + 2})
    return _settings(db, member)


def _plan_out(plan) -> dict:
    from backend.app.services.interviews import criteria_of
    return {'stages': [{'id': s.id, 'name': s.name, 'kind': s.kind, 'position': s.position,
                        **({'scorecard': criteria_of(s), 'scorecard_is_default': not s.scorecard} if s.kind == 'interview' else {})}
                       for s in plan]}


@router.get('/jobs/{job_id}/plan')
def job_plan(job_id: int, db: Session = Depends(get_db), member: Member = Depends(member_for)):
    job = job_for(db, member, job_id)
    from backend.app.services.job_plan import counts
    plan = ensure_plan(db, job, member.company)
    per_stage = counts(db, [job.id]).get(job.id, {})
    out = _plan_out(plan)
    for stage in out['stages']:
        stage['applicants'] = per_stage.get(stage['id'], 0)
    return out


@router.put('/jobs/{job_id}/plan')
def update_job_plan(job_id: int, body: PlanBody, request: Request, db: Session = Depends(get_db),
                    member: Member = Depends(require_permission('post_jobs'))):
    job = job_for(db, member, job_id)
    plan = save_plan(db, job, body.stages)
    record_event('job.plan', actor=member.user, trace_id=getattr(request.state, 'trace_id', None),
                 details={'job_id': job.id, 'stages': len(plan)})
    return _plan_out(plan)
