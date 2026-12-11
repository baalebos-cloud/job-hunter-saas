"""Slack for staff: new staff land in their department's Slack channel.

How it works:
1. The staff invitation email carries the workspace invite link (set in
   Owner console > Access control). Slack lets only Enterprise Grid apps invite
   people by email, so joining the workspace is one click by the person.
2. When they accept the Baalebos invitation, or later join Slack (Slack sends a
   ``team_join`` event), the bot finds them by email and adds them to the channel
   chosen for their department, then posts a one-line welcome there.
3. When their staff role is removed, the bot takes them out of that channel.
   Deactivating a Slack account needs a Slack admin; the console says so.

Needs SLACK_BOT_TOKEN and SLACK_SIGNING_SECRET. Without them nothing is sent to
Slack and the invitation email simply leaves the Slack part out.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import time
from datetime import datetime

import httpx
from sqlalchemy import func

from backend.app.core.config import settings
from backend.app.models.slack_staff import SlackChannel, SlackMembership, SlackSettings
from backend.app.models.user import User
from backend.app.services.departments import DEPARTMENTS, ROLE_LABELS, department_of, valid

logger = logging.getLogger(__name__)

API = 'https://slack.com/api/'
INVITE_PREFIX = 'https://join.slack.com/'
SIGNATURE_WINDOW = 300          # seconds: Slack's guidance against replayed requests
STATUS_LABELS = {'unchecked': 'Not checked yet', 'waiting': 'Waiting to join Slack', 'added': 'In channel', 'removed': 'Removed from channel',
                 'no_channel': 'No channel set for the department', 'error': 'Needs attention'}
# Slack error codes the owner can act on, in plain words.
ERRORS = {
    'not_in_channel': 'Invite the bot to this private channel: type /invite @Baalebos Bot in the channel.',
    'channel_not_found': 'The channel no longer exists or the bot cannot see it. Pick it again.',
    'is_archived': 'The channel is archived. Pick another channel.',
    'missing_scope': 'The Slack app is missing a permission. Reinstall it from the setup manifest.',
    'invalid_auth': 'SLACK_BOT_TOKEN is not valid. Copy the Bot User OAuth Token again.',
    'not_authed': 'SLACK_BOT_TOKEN is not set.',
    'account_inactive': 'The Slack app was removed from the workspace. Reinstall it.',
    'cant_invite_self': 'This is the bot itself.',
    'user_is_restricted': 'This person is a guest in Slack. Make them a full member first.',
    'ratelimited': 'Slack asked us to slow down. Try again in a minute.',
}


class SlackError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def configured() -> bool:
    return bool(settings.SLACK_BOT_TOKEN)


def explain(code: str | None) -> str | None:
    return ERRORS.get(code, f'Slack said: {code}') if code else None


def call(method: str, **params) -> dict:
    if not configured():
        raise SlackError('not_authed')
    try:
        res = httpx.post(API + method, data={k: v for k, v in params.items() if v is not None}, timeout=10,
                         headers={'Authorization': f'Bearer {settings.SLACK_BOT_TOKEN}'})
        data = res.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning('slack_call_failed method=%s error=%s', method, type(exc).__name__)
        raise SlackError('unreachable') from exc
    if not data.get('ok'):
        raise SlackError(data.get('error') or 'unknown_error')
    return data


def signature_problem(body: bytes, timestamp: str | None, signature: str | None,
                      now: float | None = None) -> str | None:
    """Why a request fails Slack's v0 HMAC-SHA256 signature check, or None when it passes.

    The reasons are safe to log: they never include the secret, the signature or the body.
    """
    secret = settings.SLACK_SIGNING_SECRET
    if not secret:
        return 'secret not set'
    if not (timestamp and signature):
        return 'signature headers missing'
    try:
        if abs((now or time.time()) - int(timestamp)) > SIGNATURE_WINDOW:
            return 'request too old'
    except ValueError:
        return 'bad timestamp'
    base = b'v0:' + timestamp.encode() + b':' + body
    expected = 'v0=' + hmac.new(secret.encode(), base, hashlib.sha256).hexdigest()
    return None if hmac.compare_digest(expected, signature) else 'signature mismatch'


def verify_signature(body: bytes, timestamp: str | None, signature: str | None, now: float | None = None) -> bool:
    """Slack signs every event with the app's signing secret (v0 HMAC-SHA256)."""
    return signature_problem(body, timestamp, signature, now) is None


# ── Settings ────────────────────────────────────────────────────────────────

def _settings(db) -> SlackSettings:
    row = db.query(SlackSettings).first()
    if row is None:
        row = SlackSettings()
        db.add(row)
        db.flush()
    return row


def invite_link(db) -> str | None:
    row = db.query(SlackSettings).first()
    return row.invite_link if row else None


def set_invite_link(db, actor, link: str | None) -> None:
    link = (link or '').strip() or None
    if link and (not link.startswith(INVITE_PREFIX) or len(link) > 300 or any(c.isspace() for c in link)):
        raise ValueError('Paste the invite link from Slack: it starts with https://join.slack.com/')
    row = _settings(db)
    row.invite_link, row.updated_by = link, getattr(actor, 'id', None)
    db.commit()


def channels() -> list[dict]:
    """Channels the bot can see: every public channel, and private ones it was invited to."""
    out, cursor = [], None
    for _ in range(20):
        data = call('conversations.list', types='public_channel,private_channel', exclude_archived='true',
                    limit=200, cursor=cursor)
        out += [{'id': c['id'], 'name': c['name'], 'is_private': bool(c.get('is_private')),
                 'bot_is_member': bool(c.get('is_member'))} for c in data.get('channels', [])]
        cursor = (data.get('response_metadata') or {}).get('next_cursor')
        if not cursor:
            break
    return sorted(out, key=lambda c: c['name'])


def set_channel(db, department: str, channel_id: str | None) -> SlackChannel | None:
    if not valid(department):
        raise ValueError('Unknown department.')
    row = db.get(SlackChannel, department)
    if not channel_id:
        if row:
            db.delete(row)
        db.commit()
        return None
    found = next((c for c in channels() if c['id'] == channel_id), None)
    if not found:
        raise ValueError('That channel is not in the workspace, or the bot cannot see it. For a private channel, '
                         'invite the bot first: /invite @Baalebos Bot')
    if row is None:
        row = SlackChannel(department=department)
        db.add(row)
    row.channel_id, row.channel_name, row.is_private = found['id'], found['name'], int(found['is_private'])
    db.commit()
    return row


def invite_hint(db, role: str, department: str | None) -> dict | None:
    """What the invitation email says about Slack, or None when no invite link is set."""
    link = invite_link(db)
    if not link:
        return None
    from backend.app.services.departments import ROLE_DEPARTMENT
    dept = department if valid(department) else ROLE_DEPARTMENT.get(role)
    channel = db.get(SlackChannel, dept) if dept else None
    return {'link': link, 'channel': channel.channel_name if channel else None}


# ── Membership ──────────────────────────────────────────────────────────────

def _membership(db, user_id: int) -> SlackMembership:
    row = db.query(SlackMembership).filter(SlackMembership.user_id == user_id).first()
    if row is None:
        row = SlackMembership(user_id=user_id)
        db.add(row)
    return row


def _audit(action: str, **details) -> None:
    try:
        from backend.app.services.audit import record_event
        record_event(action=action, actor=None, details=details)
    except Exception:  # noqa: BLE001 - auditing never breaks the flow
        pass


def _kick(row: SlackMembership) -> None:
    try:
        call('conversations.kick', channel=row.channel_id, user=row.slack_user_id)
    except SlackError as exc:
        if exc.code not in ('not_in_channel', 'channel_not_found', 'user_not_found'):
            raise


def sync(db, user: User, slack_user_id: str | None = None) -> SlackMembership | None:
    """Put a staff member in their department's channel (or take them out if they have no staff role)."""
    if not configured():
        return None
    row = _membership(db, user.id)
    if not user.role:
        remove(db, user)
        return row
    dept = department_of(user)
    channel = db.get(SlackChannel, dept) if dept else None
    try:
        if slack_user_id is None:
            try:
                slack_user_id = call('users.lookupByEmail', email=user.email)['user']['id']
            except SlackError as exc:
                if exc.code != 'users_not_found':
                    raise
        # Moving department: leave the old channel first.
        if (row.status == 'added' and row.slack_user_id and row.channel_id
                and (channel is None or row.channel_id != channel.channel_id)):
            _kick(row)
            _audit('slack.member_removed', target_user_id=user.id, channel_id=row.channel_id, reason='department')
            row.status = 'removed'
        row.department = dept
        if channel is None:
            row.status, row.detail = 'no_channel', None
            row.slack_user_id = slack_user_id or row.slack_user_id
            db.commit()
            return row
        if not slack_user_id:
            row.status, row.detail, row.channel_id = 'waiting', None, channel.channel_id
            db.commit()
            return row
        if not channel.is_private:
            try:
                call('conversations.join', channel=channel.channel_id)
            except SlackError as exc:
                if exc.code not in ('already_in_channel', 'method_not_supported_for_channel_type'):
                    raise
        already = False
        try:
            call('conversations.invite', channel=channel.channel_id, users=slack_user_id)
        except SlackError as exc:
            if exc.code != 'already_in_channel':
                raise
            already = True
        if not already:
            label = ROLE_LABELS.get(user.role, 'staff')
            try:
                call('chat.postMessage', channel=channel.channel_id,
                     text=f'Welcome <@{slack_user_id}>, who joins Baalebos as {label}.')
            except SlackError:
                pass                                   # the welcome line is a courtesy
            _audit('slack.member_added', target_user_id=user.id, channel_id=channel.channel_id)
        row.slack_user_id, row.channel_id, row.status, row.detail = slack_user_id, channel.channel_id, 'added', None
    except SlackError as exc:
        row.status, row.detail = 'error', exc.code[:200]
        logger.warning('slack_sync_failed user_id=%s error=%s', user.id, exc.code)
    db.commit()
    return row


def remove(db, user: User) -> None:
    if not configured():
        return
    row = db.query(SlackMembership).filter(SlackMembership.user_id == user.id).first()
    if row is None:
        return
    if row.status == 'added' and row.slack_user_id and row.channel_id:
        try:
            _kick(row)
            _audit('slack.member_removed', target_user_id=user.id, channel_id=row.channel_id, reason='role_removed')
            row.status, row.detail = 'removed', None
        except SlackError as exc:
            row.status, row.detail = 'error', exc.code[:200]
    elif row.status != 'error':
        row.status, row.detail = 'removed', None
    db.commit()


def sync_staff(db, department: str | None = None) -> int:
    """Check every staff member (or one department's) in Slack now. Returns how many were checked.

    Each person's outcome is recorded on their own row by sync(), so one failure doesn't stop the rest.
    """
    people = db.query(User).filter(User.role.isnot(None)).order_by(User.id).all()
    if department:
        people = [u for u in people if department_of(u) == department]
    for user in people:
        sync(db, user)
    return len(people)


def run_sync(user_id: int) -> None:
    """Background task with its own session. Never raises."""
    from backend.app import database
    db = database.SessionLocal()
    try:
        user = db.get(User, user_id)
        if user:
            sync(db, user)
    except Exception:  # noqa: BLE001
        logger.exception('slack_run_sync_failed user_id=%s', user_id)
    finally:
        db.close()


def run_remove(user_id: int) -> None:
    """Background task with its own session. Never raises."""
    from backend.app import database
    db = database.SessionLocal()
    try:
        user = db.get(User, user_id)
        if user:
            remove(db, user)
    except Exception:  # noqa: BLE001
        logger.exception('slack_run_remove_failed user_id=%s', user_id)
    finally:
        db.close()


def run_event(payload: dict) -> None:
    from backend.app import database
    db = database.SessionLocal()
    try:
        handle_event(db, payload)
    except Exception:  # noqa: BLE001
        logger.exception('slack_event_failed')
    finally:
        db.close()


def handle_event(db, payload: dict) -> None:
    """A Slack event. Only ``team_join`` matters: a new workspace member who is Baalebos staff."""
    event = payload.get('event') or {}
    if payload.get('type') != 'event_callback' or event.get('type') != 'team_join':
        return
    member = event.get('user') or {}
    email = ((member.get('profile') or {}).get('email') or '').strip().lower()
    if not email or member.get('is_bot'):
        return
    user = db.query(User).filter(func.lower(User.email) == email, User.role.isnot(None)).first()
    if user:
        sync(db, user, slack_user_id=member.get('id'))


# ── Console view ────────────────────────────────────────────────────────────

def overview(db, with_channels: bool = True) -> dict:
    mapped = {c.department: c for c in db.query(SlackChannel).all()}
    rows = {m.user_id: m for m in db.query(SlackMembership).all()}
    staff = db.query(User).filter(User.role.isnot(None)).order_by(User.full_name, User.id).all()
    available, problem = [], None
    if with_channels and configured():
        try:
            available = channels()
        except SlackError as exc:
            problem = explain(exc.code)
    members = []
    for user in staff:
        m = rows.get(user.id)
        dept = department_of(user)
        status = m.status if m else ('unchecked' if configured() else None)   # never looked up in Slack yet
        members.append({'user_id': user.id, 'name': user.full_name or 'Team member', 'role': user.role,
                        'department': dept, 'channel': mapped[dept].channel_name if dept in mapped else None,
                        'status': status, 'status_label': STATUS_LABELS.get(status),
                        'problem': explain(m.detail) if m and m.status == 'error' else None,
                        'updated_at': m.updated_at.isoformat() + 'Z' if m and m.updated_at else None})
    return {
        'configured': configured(), 'events_ready': bool(settings.SLACK_SIGNING_SECRET),
        'problem': problem, 'invite_link': invite_link(db),
        'departments': [{'key': k, 'label': v[0], 'channel_id': mapped[k].channel_id if k in mapped else None,
                         'channel_name': mapped[k].channel_name if k in mapped else None,
                         'is_private': bool(mapped[k].is_private) if k in mapped else False}
                        for k, v in DEPARTMENTS.items()],
        'channels': available, 'members': members, 'status_labels': STATUS_LABELS,
        'checked_at': datetime.utcnow().isoformat() + 'Z',
    }
