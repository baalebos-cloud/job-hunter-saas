"""Hiring reports (totals only). Admins and Recruiters see every company job; Hiring
managers see the jobs they are on. Interviewers do not see reports."""
import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.services import reports
from backend.app.services.workspace import Member, job_for, member_for, visible_jobs

router = APIRouter(tags=['Employer workspace'])


def _report(db: Session, member: Member, job_id: int | None, days: int) -> dict:
    if member.role == 'interviewer' and not member.platform_owner:
        raise HTTPException(403, 'Reports are for admins, recruiters and hiring managers.')
    if days not in reports.PERIODS:
        raise HTTPException(400, 'Choose a period: 30, 90 or 365 days, or 0 for all time.')
    jobs = [job_for(db, member, job_id)] if job_id else visible_jobs(db, member).all()
    return reports.build(db, jobs, days=days, company=member.company, single_job=bool(job_id))


@router.get('/reports')
def hiring_report(job_id: int | None = None, days: int = Query(90), db: Session = Depends(get_db),
                  member: Member = Depends(member_for)):
    return _report(db, member, job_id, days)


@router.get('/reports.csv')
def hiring_report_csv(job_id: int | None = None, days: int = Query(90), db: Session = Depends(get_db),
                      member: Member = Depends(member_for)):
    report = _report(db, member, job_id, days)
    out = io.StringIO()
    writer = csv.writer(out)
    for row in reports.csv_rows(report):
        # Guard against spreadsheet formula injection from stored labels.
        writer.writerow([f"'{v}" if isinstance(v, str) and v[:1] in ('=', '+', '-', '@') else v for v in row])
    name = f"hiring-report-{report['period']['to']}.csv"
    return StreamingResponse(iter([out.getvalue()]), media_type='text/csv',
                             headers={'Content-Disposition': f'attachment; filename="{name}"'})
