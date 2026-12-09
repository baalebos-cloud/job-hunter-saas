"""Team console: Legal monthly summary (see services/legal_summary.py).

Totals only, so anyone who can read the Legal console or the compliance
register may see it, including Legal viewer (auditors, outside counsel).
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import get_current_user
from backend.app.dependencies.roles import _forbidden, has_permission
from backend.app.services import legal_summary as svc
from backend.app.services.audit import record_event

router = APIRouter(tags=['Legal summary'])


def reader(current_user=Depends(get_current_user), db: Session = Depends(get_db)):
    if not (has_permission(db, current_user, 'legal:read') or has_permission(db, current_user, 'compliance:read')):
        _forbidden('legal:read')
    from backend.app.services.mfa import admin_2fa_required
    if admin_2fa_required() and not current_user.totp_enabled_at:
        raise HTTPException(403, {'code': 'mfa_enrollment_required',
                                  'message': 'Turn on two-step verification to use the console.'})
    return current_user


def _summary(db: Session, month: str | None) -> dict:
    try:
        return svc.summary(db, month)
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@router.get('')
def monthly_summary(month: str | None = None, db: Session = Depends(get_db), user=Depends(reader)):
    return {**_summary(db, month), 'months': svc.months_available(db)}


@router.get('.csv')
def monthly_summary_csv(request: Request, month: str | None = None, db: Session = Depends(get_db),
                        user=Depends(reader)):
    data = _summary(db, month)
    record_event('legal.summary_exported', actor=user, trace_id=getattr(request.state, 'trace_id', None),
                 details={'month': data['month']})
    return Response(svc.to_csv(data), media_type='text/csv', headers={
        'Content-Disposition': f'attachment; filename="legal-summary-{data["month"]}.csv"',
        'Cache-Control': 'private, no-store'})
