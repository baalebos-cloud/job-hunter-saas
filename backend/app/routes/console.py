"""Team console (Owner console tabs for staff: product, marketing, finance, legal...).

Each endpoint requires its own permission plus two-step verification
(``require_console``). Only the finance attention list returns personal data,
and only to roles with ``finance:customers``; every such read is audited.
"""
import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.roles import CONSOLE_PERMISSIONS, has_permission, require_console, role_permissions
from backend.app.dependencies.auth import get_current_user
from backend.app.models.growth import PARTNERS, bump
from backend.app.services import departments, finance
from backend.app.services import growth as svc

router = APIRouter(tags=['Team console'])
track_router = APIRouter(tags=['Tracking'])


@router.get('/analytics')
def analytics(days: int = Query(30, ge=7, le=90), db: Session = Depends(get_db),
              _=Depends(require_console('analytics:read'))):
    return svc.analytics(db, days)


@router.get('/growth')
def growth(days: int = Query(30, ge=7, le=365), db: Session = Depends(get_db),
           _=Depends(require_console('growth:read'))):
    return svc.growth(db, days)


@router.get('/growth.csv')
def growth_csv(days: int = Query(30, ge=7, le=365), db: Session = Depends(get_db),
               _=Depends(require_console('growth:read'))):
    out = io.StringIO()
    csv.writer(out).writerows(svc.growth_csv_rows(svc.growth(db, days)))
    return Response(out.getvalue(), media_type='text/csv',
                    headers={'Content-Disposition': f'attachment; filename="baalebos-growth-{days}d.csv"'})


@router.get('/campaigns')
def campaigns(days: int = Query(90, ge=7, le=365), db: Session = Depends(get_db),
              _=Depends(require_console('campaigns:read'))):
    return svc.campaigns(db, days)


@router.get('/content')
def content(db: Session = Depends(get_db), _=Depends(require_console('content:read'))):
    return svc.content(db)


def _any_console(current_user=Depends(get_current_user), db: Session = Depends(get_db)):
    """Anyone who can open the console (any console permission), with the two-step rule."""
    from backend.app.services.mfa import admin_2fa_required
    if not current_user.is_verified or not set(CONSOLE_PERMISSIONS) & role_permissions(db, current_user.role):
        raise HTTPException(403, 'You do not have permission to perform this action.')
    if admin_2fa_required() and not current_user.totp_enabled_at:
        raise HTTPException(403, {'code': 'mfa_enrollment_required',
                                  'message': 'Turn on two-step verification to use the console.'})
    return current_user


@router.get('/team')
def my_team(db: Session = Depends(get_db), me=Depends(_any_console)):
    """Who is in my department (admins: every department). Names and roles only."""
    return departments.team_view(db, me, see_all=has_permission(db, me, 'users:manage_roles'))


@router.get('/finance')
def finance_summary(db: Session = Depends(get_db), me=Depends(require_console('finance:read'))):
    customers = has_permission(db, me, 'finance:customers')
    data = finance.summary(db, include_customers=customers)
    if customers and data.get('attention'):
        try:
            from backend.app.services.audit import record_event
            record_event(action='finance.customers_viewed', actor=me, details={'rows': len(data['attention'])})
        except Exception:
            pass
    return data


@router.get('/finance.csv')
def finance_csv(db: Session = Depends(get_db), _=Depends(require_console('finance:read'))):
    out = io.StringIO()
    csv.writer(out).writerows(finance.csv_rows(finance.summary(db, include_customers=False)))
    return Response(out.getvalue(), media_type='text/csv',
                    headers={'Content-Disposition': 'attachment; filename="baalebos-finance-12-months.csv"'})


class PartnerClick(BaseModel):
    partner: str = Field(..., max_length=40)


@track_router.post('/partner-click', status_code=204)
def partner_click(body: PartnerClick, request: Request, db: Session = Depends(get_db)):
    """Count one click on a referral partner card. Counts only: nothing about the visitor is stored."""
    if body.partner not in PARTNERS:
        raise HTTPException(404, 'Unknown partner.')
    from backend.app.core.client_ip import client_ip
    from backend.app.core.rate_limit import hit
    allowed, _ = hit(f'partner-click:{client_ip(request)}:{body.partner}', 10, 3600)   # one person cannot inflate it
    if allowed:
        bump(db, f'partner_click:{body.partner}')
    return Response(status_code=204)
