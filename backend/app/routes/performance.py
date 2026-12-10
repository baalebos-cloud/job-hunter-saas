"""Marketing > Performance (see services/performance.py) and the user feedback form.

Console (``/api/v1/console/performance``): ``growth:read``. Totals only; feedback
comments are shown without names, emails or dates.

Feedback (``/api/v1/feedback``): any signed-in account that is not a staff account,
at most once per calendar month.
"""
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.auth import get_current_user
from backend.app.dependencies.roles import require_console
from backend.app.services import performance as svc
from backend.app.services.audit import record_event
from backend.app.services.marketing import WorkflowError

router = APIRouter(tags=['Performance'])
feedback_router = APIRouter(tags=['Feedback'])
read = require_console('growth:read')


class FeedbackIn(BaseModel):
    rating: int = Field(..., ge=1, le=5)
    comment: str | None = Field(None, max_length=1000)


def _today() -> date:
    return datetime.utcnow().date()


def _report(db: Session, month: str | None) -> dict:
    try:
        return svc.report(db, month, _today())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get('')
def performance(month: str | None = None, db: Session = Depends(get_db), _=Depends(read)):
    return _report(db, month)


@router.get('.csv')
def performance_csv(request: Request, month: str | None = None, db: Session = Depends(get_db), user=Depends(read)):
    data = _report(db, month)
    record_event('performance.report_downloaded', actor=user, trace_id=getattr(request.state, 'trace_id', None),
                 details={'month': data['month']})
    return Response(svc.report_csv(data), media_type='text/csv',
                    headers={'Content-Disposition': f'attachment; filename="baalebos-performance-{data["month"]}.csv"'})


@feedback_router.get('')
def feedback_status(db: Session = Depends(get_db), user=Depends(get_current_user)):
    return {'can_give': svc.can_give_feedback(db, user, _today()), 'month': svc.month_key(_today())}


@feedback_router.post('', status_code=201)
def give_feedback(body: FeedbackIn, db: Session = Depends(get_db), user=Depends(get_current_user)):
    try:
        svc.give_feedback(db, user, body.rating, body.comment, _today())
    except WorkflowError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {'can_give': False, 'message': 'Thank you for your feedback.'}
