"""Interview plans: the ordered stages an application moves through for one job.

Every employer job has a plan. The first stage (kind ``review``) and the last
(kind ``offer``) are fixed; the stages between are the company's default plan
unless edited for the job. Jobs and applications created before plans existed
get theirs on first use, so nothing an employer had is lost.
"""
from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.models.application import Application
from backend.app.models.company import DEFAULT_STAGES, MAX_STAGES, Company, InterviewStage
from backend.app.models.job import Job

FIRST, LAST = DEFAULT_STAGES[0], DEFAULT_STAGES[-1]


def clean_names(names) -> list[str]:
    """Middle stage names: trimmed, 1-60 characters, unique (case-insensitive), within the stage limit."""
    out, seen = [], {FIRST.lower(), LAST.lower()}
    for raw in names or []:
        name = ' '.join(str(raw or '').split())[:60]
        if not name:
            raise HTTPException(400, 'Every stage needs a name.')
        if name.lower() in seen:
            raise HTTPException(400, f'“{name}” is used twice. Give each stage its own name.')
        seen.add(name.lower())
        out.append(name)
    if len(out) + 2 > MAX_STAGES:
        raise HTTPException(400, f'An interview plan can have at most {MAX_STAGES} stages.')
    return out


def company_middle(company: Company | None) -> list[str]:
    stored = (company.default_stages if company else None) or DEFAULT_STAGES[1:-1]
    return [s for s in stored if isinstance(s, str) and s.strip()]


def stages(db: Session, job_id: int) -> list[InterviewStage]:
    return (db.query(InterviewStage).filter(InterviewStage.job_id == job_id)
            .order_by(InterviewStage.position).all())


def _new_plan(db: Session, job: Job, middle: list[str]) -> list[InterviewStage]:
    names = [FIRST, *middle, LAST]
    rows = [InterviewStage(job_id=job.id, name=n, position=i,
                           kind='review' if i == 0 else 'offer' if i == len(names) - 1 else 'interview')
            for i, n in enumerate(names)]
    db.add_all(rows)
    db.flush()
    return rows


def stage_for_status(plan: list[InterviewStage], status: str | None, current_id: int | None = None):
    """The stage matching an application status from before plans existed (rejected keeps its stage)."""
    if status == 'rejected':
        return current_id or plan[0].id
    if status in ('offer', 'hired'):
        return plan[-1].id
    if status == 'interview':
        middle = [s for s in plan if s.kind == 'interview']
        # "Interview" status = the first stage named like an interview, else the first middle stage.
        named = [s for s in middle if 'interview' in s.name.lower()]
        return (named or middle or plan[:1])[0].id
    return plan[0].id


def ensure_plan(db: Session, job: Job, company: Company | None = None) -> list[InterviewStage]:
    """The job's plan, creating it (and placing existing applications) if the job has none yet."""
    plan = stages(db, job.id)
    changed = False
    if not plan:
        company = company or (db.get(Company, job.company_id) if job.company_id else None)
        plan = _new_plan(db, job, company_middle(company))
        changed = True
    if job.job_status is None:
        job.job_status = 'open' if job.is_active else 'closed'
        changed = True
    unplaced = db.query(Application).filter(Application.job_id == job.id, Application.stage_id.is_(None)).all()
    for app in unplaced:
        app.stage_id = stage_for_status(plan, app.status)
        changed = True
    if changed:
        db.commit()
    return plan


def save_plan(db: Session, job: Job, entries: list[dict]) -> list[InterviewStage]:
    """Replace the middle stages with ``entries`` ([{id?, name}], in order). Stages that still
    hold applications can be renamed or moved but not removed."""
    plan = ensure_plan(db, job)
    first, last = plan[0], plan[-1]
    current = {s.id: s for s in plan[1:-1]}
    names = clean_names([e.get('name') for e in entries])
    keep_ids = []
    for entry in entries:
        sid = entry.get('id')
        if sid is not None:
            if sid not in current:
                raise HTTPException(400, 'That stage is not part of this job’s plan. Reload and try again.')
            keep_ids.append(sid)
    removed = [s for sid, s in current.items() if sid not in keep_ids]
    if removed:
        busy = dict(db.query(Application.stage_id, func.count(Application.id))
                    .filter(Application.stage_id.in_([s.id for s in removed])).group_by(Application.stage_id).all())
        blocked = [s.name for s in removed if busy.get(s.id)]
        if blocked:
            raise HTTPException(409, f'Move the applicants out of {", ".join(blocked)} before removing '
                                     f'{"it" if len(blocked) == 1 else "them"}.')
        for s in removed:
            db.delete(s)
    for i, (entry, name) in enumerate(zip(entries, names), start=1):
        row = current.get(entry.get('id')) if entry.get('id') is not None else None
        if row is None:
            row = InterviewStage(job_id=job.id, kind='interview')
            db.add(row)
        row.name, row.position = name, i
    last.position = len(names) + 1
    first.position = 0
    db.commit()
    return stages(db, job.id)


def counts(db: Session, job_ids: list[int]) -> dict[int, dict[int, int]]:
    """Active (not rejected) applications per stage, per job: {job_id: {stage_id: n}}."""
    if not job_ids:
        return {}
    rows = (db.query(Application.job_id, Application.stage_id, func.count(Application.id))
            .filter(Application.job_id.in_(job_ids), Application.stage_id.isnot(None),
                    Application.status != 'rejected')
            .group_by(Application.job_id, Application.stage_id).all())
    out: dict[int, dict[int, int]] = {}
    for job_id, stage_id, n in rows:
        out.setdefault(job_id, {})[stage_id] = n
    return out
