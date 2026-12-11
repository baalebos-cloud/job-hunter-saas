"""Slack for staff (see services/slack_staff.py).

- ``/api/v1/integrations/slack/events``: Slack's Events API. Every request must
  carry a valid signature from the app's signing secret; nothing else is accepted.
- ``/api/v1/rbac/slack``: Owner console > Access control > Slack: the invite
  link, the channel for each department and where each staff member stands.
"""
import json
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.dependencies.roles import require_permission
from backend.app.models.user import User
from backend.app.services import slack_staff as svc
from backend.app.services.audit import record_event

events = APIRouter(tags=['Slack'])
console = APIRouter(tags=['Slack'])
logger = logging.getLogger(__name__)


@events.post('/events')
async def slack_events(request: Request, background: BackgroundTasks):
    body = await request.body()
    problem = svc.signature_problem(body, request.headers.get('x-slack-request-timestamp'),
                                    request.headers.get('x-slack-signature'))
    if problem:
        # The reason only (never the secret, signature or body), so the owner can see why Slack's
        # Request URL check failed in the API logs.
        logger.warning('Slack event rejected: %s', problem)
        raise HTTPException(401, 'Invalid signature.')
    try:
        payload = json.loads(body or b'{}')
    except ValueError as exc:
        raise HTTPException(400, 'Invalid JSON.') from exc
    if payload.get('type') == 'url_verification':
        return {'challenge': payload.get('challenge')}
    background.add_task(svc.run_event, payload)        # answer Slack within 3 seconds; work after
    return {'ok': True}


class LinkIn(BaseModel):
    invite_link: str | None = Field(None, max_length=300)


class ChannelIn(BaseModel):
    channel_id: str | None = Field(None, max_length=20)


def _audit(actor, action: str, **details):
    record_event(action=f'slack.{action}', actor=actor, details=details)


def _guard(fn, db: Session):
    try:
        return fn()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    except svc.SlackError as exc:
        db.rollback()
        raise HTTPException(502, svc.explain(exc.code)) from exc


@console.get('')
def overview(db: Session = Depends(get_db), _=Depends(require_permission('users:read'))):
    return svc.overview(db)


@console.put('/invite-link')
def set_link(body: LinkIn, db: Session = Depends(get_db), actor=Depends(require_permission('users:manage_roles'))):
    _guard(lambda: svc.set_invite_link(db, actor, body.invite_link), db)
    _audit(actor, 'invite_link_changed', set=bool(body.invite_link and body.invite_link.strip()))
    return svc.overview(db)


@console.put('/channels/{department}')
def set_channel(department: str, body: ChannelIn, db: Session = Depends(get_db),
                actor=Depends(require_permission('users:manage_roles'))):
    if body.channel_id and not svc.configured():
        raise HTTPException(409, 'Add SLACK_BOT_TOKEN on Railway first.')
    _guard(lambda: svc.set_channel(db, department, body.channel_id), db)
    _audit(actor, 'channel_set', department=department, channel_id=body.channel_id)
    if body.channel_id:
        _guard(lambda: svc.sync_staff(db, department), db)    # add the department's staff straight away
    return svc.overview(db)


@console.post('/check-all')
def check_all(db: Session = Depends(get_db), actor=Depends(require_permission('users:manage_roles'))):
    """Check every staff member in Slack now, e.g. staff who joined before Slack was connected."""
    if not svc.configured():
        raise HTTPException(409, 'Add SLACK_BOT_TOKEN on Railway first.')
    checked = _guard(lambda: svc.sync_staff(db), db)
    _audit(actor, 'all_checked', checked=checked)
    return svc.overview(db)


@console.post('/members/{user_id}/sync')
def resync(user_id: int, db: Session = Depends(get_db), actor=Depends(require_permission('users:manage_roles'))):
    """Try again for one staff member, e.g. after inviting the bot to a private channel."""
    if not svc.configured():
        raise HTTPException(409, 'Add SLACK_BOT_TOKEN on Railway first.')
    user = db.get(User, user_id)
    if not user or not user.role:
        raise HTTPException(404, 'Staff member not found.')
    svc.sync(db, user)
    _audit(actor, 'member_synced', target_user_id=user.id)
    return svc.overview(db)
