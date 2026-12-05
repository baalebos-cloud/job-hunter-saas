"""Interviews and scorecards.

Rules:
- An interview belongs to an interview stage of the job's plan and has a panel of
  people from the employer's team. The candidate and the panel get an email with a
  calendar invite (.ics); changes and cancellations send an update to the same event.
- Each panelist fills in one scorecard per interview: a 1-4 rating per criterion of
  the stage, notes and a recommendation.
- Nobody sees other people's scorecards for an applicant until they have submitted
  their own for that applicant (to avoid anchoring). Admins and Recruiters see all.
- Interviewers only see the applicants they are booked to interview.
- Scores never move, advance or decline anyone.
"""
from __future__ import annotations

import html
import re
import secrets
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session

from backend.app.models.application import Application
from backend.app.models.company import InterviewStage
from backend.app.models.interview import Interview, InterviewPanelist, Scorecard
from backend.app.models.user import User

LOCATION_KINDS = ('video', 'phone', 'onsite')
RECOMMENDATIONS = ('strong_no', 'no', 'yes', 'strong_yes')
RECOMMENDATION_LABELS = {'strong_no': 'Strong no', 'no': 'No', 'yes': 'Yes', 'strong_yes': 'Strong yes'}
RATING_LABELS = {1: 'Poor', 2: 'Mixed', 3: 'Good', 4: 'Excellent'}
MAX_CRITERIA = 10
MAX_PANEL = 8
DURATIONS = (15, 480)
DEFAULT_CRITERIA = [
    {'id': 'c_role_skills', 'label': 'Skills for the role'},
    {'id': 'c_problem_solving', 'label': 'Problem solving'},
    {'id': 'c_communication', 'label': 'Communication'},
]
_CRITERION_ID = re.compile(r'^c_[a-z0-9_]{3,30}$')


# ── Criteria ────────────────────────────────────────────────────────────────

def criteria_of(stage: InterviewStage | None) -> list[dict]:
    stored = getattr(stage, 'scorecard', None) if stage else None
    return stored if isinstance(stored, list) and stored else [dict(c) for c in DEFAULT_CRITERIA]


def normalize_criteria(raw) -> list[dict]:
    from backend.app.utils.sanitize import sanitize_untrusted_text
    if not isinstance(raw, list) or not raw:
        raise ValueError('Add at least one thing to rate.')
    if len(raw) > MAX_CRITERIA:
        raise ValueError(f'Keep up to {MAX_CRITERIA} things to rate.')
    out, ids, labels = [], set(), set()
    for n, item in enumerate(raw, 1):
        label = ' '.join(sanitize_untrusted_text((item or {}).get('label') if isinstance(item, dict) else '').split())[:80]
        if len(label) < 2:
            raise ValueError(f'Criterion {n} needs a name.')
        if label.casefold() in labels:
            raise ValueError(f'"{label}" is listed twice.')
        cid = item.get('id')
        if not (isinstance(cid, str) and _CRITERION_ID.match(cid)) or cid in ids:
            cid = 'c_' + secrets.token_hex(4)
        ids.add(cid)
        labels.add(label.casefold())
        out.append({'id': cid, 'label': label})
    return out


# ── Scheduling ──────────────────────────────────────────────────────────────

def parse_start(value: str, now: datetime | None = None) -> datetime:
    """An ISO time with an offset (from the browser) -> naive UTC. Must be in the next year."""
    now = now or datetime.utcnow()
    try:
        moment = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        raise ValueError('Choose a date and time for the interview.') from None
    if moment.tzinfo is None:
        raise ValueError('The interview time needs a time zone.')
    utc = moment.astimezone(ZoneInfo('UTC')).replace(tzinfo=None)
    if utc < now - timedelta(minutes=5):
        raise ValueError('Choose a time in the future.')
    if utc > now + timedelta(days=366):
        raise ValueError('Choose a time within the next year.')
    return utc


def check_timezone(name: str | None) -> str:
    name = (name or 'UTC').strip()
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError('That time zone is not recognised.') from None
    return name


def check_place(kind: str, location: str | None) -> str | None:
    from backend.app.utils.sanitize import sanitize_untrusted_text
    if kind not in LOCATION_KINDS:
        raise ValueError('Choose video call, phone call or in person.')
    location = ' '.join(sanitize_untrusted_text(location or '').split())[:300] or None
    if kind == 'video' and not (location and re.match(r'^https://[^\s<>"]+$', location)):
        raise ValueError('Paste the video call link (it starts with https://).')
    if kind == 'onsite' and (not location or len(location) < 5):
        raise ValueError('Enter the address where the interview takes place.')
    return location


def panel_ids(interview_id: int, db: Session) -> list[int]:
    return [r.user_id for r in db.query(InterviewPanelist.user_id).filter(InterviewPanelist.interview_id == interview_id)
            .order_by(InterviewPanelist.id)]


def interview_ids_for(db: Session, user_id: int) -> set[int]:
    return {r.interview_id for r in db.query(InterviewPanelist.interview_id).filter(InterviewPanelist.user_id == user_id)}


def application_ids_for_interviewer(db: Session, user_id: int, job_id: int | None = None) -> set[int]:
    q = (db.query(Interview.application_id).join(InterviewPanelist, InterviewPanelist.interview_id == Interview.id)
         .filter(InterviewPanelist.user_id == user_id))
    if job_id is not None:
        q = q.filter(Interview.job_id == job_id)
    return {r.application_id for r in q}


def only_own_interviews(member) -> bool:
    """Company Interviewers see only the applicants they are booked to interview."""
    return member.role == 'interviewer' and not member.platform_owner


# ── Calendar invite ─────────────────────────────────────────────────────────

def _ics_text(value: str) -> str:
    return (value or '').replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\r', '').replace('\n', '\\n')


def _fold(line: str) -> str:
    raw = line.encode('utf-8')
    if len(raw) <= 75:
        return line
    parts, current = [], b''
    for ch in line:
        b = ch.encode('utf-8')
        if len(current) + len(b) > (75 if not parts else 74):
            parts.append(current.decode('utf-8'))
            current = b''
        current += b
    parts.append(current.decode('utf-8'))
    return '\r\n '.join(parts)


def ics(interview: Interview, *, title: str, description: str, organizer_name: str, attendees: list[str],
        cancel: bool = False) -> bytes:
    from backend.app.core.config import settings
    stamp = lambda d: d.strftime('%Y%m%dT%H%M%SZ')  # noqa: E731
    end = interview.starts_at + timedelta(minutes=interview.duration_minutes)
    where = interview.location or ('Phone call' if interview.location_kind == 'phone' else '')
    lines = [
        'BEGIN:VCALENDAR', 'PRODID:-//Baalebos//Interviews//EN', 'VERSION:2.0', 'CALSCALE:GREGORIAN',
        f'METHOD:{"CANCEL" if cancel else "REQUEST"}', 'BEGIN:VEVENT',
        f'UID:{interview.uid}@baalebo.xyz', f'SEQUENCE:{interview.sequence}', f'DTSTAMP:{stamp(datetime.utcnow())}',
        f'DTSTART:{stamp(interview.starts_at)}', f'DTEND:{stamp(end)}',
        f'SUMMARY:{_ics_text(title)}', f'DESCRIPTION:{_ics_text(description)}',
        *([f'LOCATION:{_ics_text(where)}'] if where else []),
        *([f'URL:{interview.location}'] if interview.location_kind == 'video' and interview.location else []),
        f'ORGANIZER;CN={_ics_text(organizer_name)}:mailto:{settings.EMAILS_FROM_EMAIL}',
        *[f'ATTENDEE;ROLE=REQ-PARTICIPANT;RSVP=FALSE:mailto:{a}' for a in attendees if a],
        f'STATUS:{"CANCELLED" if cancel else "CONFIRMED"}', 'END:VEVENT', 'END:VCALENDAR',
    ]
    return ('\r\n'.join(_fold(line) for line in lines) + '\r\n').encode('utf-8')


# ── Emails ──────────────────────────────────────────────────────────────────

def when_text(interview: Interview) -> str:
    """"Tue 9 Dec 2026, 14:00-14:45 (Africa/Lagos) · 13:00 UTC"."""
    zone = ZoneInfo(interview.timezone or 'UTC')
    start = interview.starts_at.replace(tzinfo=ZoneInfo('UTC'))
    local, end = start.astimezone(zone), (start + timedelta(minutes=interview.duration_minutes)).astimezone(zone)
    text = f"{local.strftime('%a')} {local.day} {local.strftime('%b %Y')}, {local:%H:%M}-{end:%H:%M} ({interview.timezone})"
    return text if interview.timezone == 'UTC' else f'{text} · {start:%H:%M} UTC'


def _place_html(interview: Interview) -> str:
    if interview.location_kind == 'video':
        link = html.escape(interview.location or '', quote=True)
        return f'Video call: <a href="{link}" style="color:#059669;">{link}</a>'
    if interview.location_kind == 'phone':
        return 'Phone call' + (f': {html.escape(interview.location)}' if interview.location else ' to the number in your application')
    return f'In person: {html.escape(interview.location or "")}'


def candidate_email(interview: Interview, *, application: Application, stage_name: str, panel: list[str],
                    kind: str) -> tuple[str, str]:
    """(subject, html) for the candidate. ``kind``: new | updated | cancelled."""
    from backend.app.services.support import _layout
    job = application.job
    title, company = (job.title if job else 'the role'), (job.company if job else 'the employer')
    name = ((application.applicant_details or {}).get('full_name') or (application.user.full_name if application.user else '') or '').split()
    hello = html.escape(name[0]) if name else 'there'
    p = lambda t: f'<p style="color:#475569;font-size:14px;line-height:1.6;">{t}</p>'  # noqa: E731
    if kind == 'cancelled':
        subject = f'Interview cancelled: {title} at {company}'
        body = (p(f'Hi {hello}, your {html.escape(stage_name)} for the {html.escape(title)} role at {html.escape(company)} '
                  f'on {html.escape(when_text(interview))} has been cancelled.')
                + p('The employer will contact you if they would like to arrange another time.'))
        return subject, _layout('Interview cancelled', body)
    subject = f'{"Updated interview" if kind == "updated" else "Interview"}: {title} at {company}'
    rows = [('When', html.escape(when_text(interview))), ('Length', f'{interview.duration_minutes} minutes'),
            ('Where', _place_html(interview))]
    if panel:
        rows.append(('With', html.escape(', '.join(panel))))
    table = ''.join(f'<tr><td style="color:#64748b;padding:4px 14px 4px 0;vertical-align:top;">{k}</td>'
                    f'<td style="color:#0f172a;">{v}</td></tr>' for k, v in rows)
    lead = ('The details of your interview have changed. The new details are below.' if kind == 'updated' else
            f'{html.escape(company)} would like to interview you for the {html.escape(title)} role.')
    note = p(html.escape(interview.message).replace('\n', '<br>')) if interview.message else ''
    body = (p(f'Hi {hello}, {lead}') + f'<table style="font-size:14px;margin:12px 0;">{table}</table>' + note
            + p('A calendar invite is attached. If you cannot make this time, reply to the employer or contact them '
                'through the details in the job posting.'))
    return subject, _layout('Interview updated' if kind == 'updated' else 'Interview invitation', body)


def panel_email(interview: Interview, *, application: Application, stage_name: str, kind: str) -> tuple[str, str]:
    from backend.app.services.support import _layout
    job = application.job
    who = (application.applicant_details or {}).get('full_name') or (application.user.full_name if application.user else 'the candidate')
    verb = {'new': 'You are interviewing', 'updated': 'Updated interview with', 'cancelled': 'Cancelled: interview with'}[kind]
    subject = f'{verb} {who} · {job.title if job else ""}'.strip(' ·')
    body = (f'<p style="color:#475569;font-size:14px;line-height:1.6;">{html.escape(stage_name)} with '
            f'<strong>{html.escape(who)}</strong> for {html.escape(job.title if job else "the role")}: '
            f'{html.escape(when_text(interview))}. {_place_html(interview)}.</p>'
            + ('' if kind == 'cancelled' else
               '<p style="color:#475569;font-size:14px;line-height:1.6;">Fill in your scorecard in the Employer portal under '
               '<strong>My interviews</strong> after the interview.</p>'))
    return subject, _layout('Interview cancelled' if kind == 'cancelled' else 'Interview on your calendar', body)


def send_notices(db: Session, interview_id: int, kind: str) -> dict:
    """Email the candidate and the panel (with the calendar invite). Never raises."""
    from backend.app.services.support import _deliver
    interview = db.get(Interview, interview_id)
    if not interview:
        return {'candidate': False, 'panel': 0}
    application = db.get(Application, interview.application_id)
    stage = db.get(InterviewStage, interview.stage_id) if interview.stage_id else None
    stage_name = stage.name if stage else 'Interview'
    panel_users = [u for u in (db.get(User, uid) for uid in panel_ids(interview.id, db)) if u]
    names = [(u.full_name or '').split()[0] for u in panel_users if (u.full_name or '').strip()]
    to = (application.applicant_details or {}).get('email') or (application.user.email if application.user else None)
    job = application.job
    title = f'{stage_name}: {job.title if job else "Interview"}' + (f' at {job.company}' if job and job.company else '')
    invite = ics(interview, title=title, description=f'{stage_name} for {job.title if job else "the role"}.',
                 organizer_name=job.company if job and job.company else 'Baalebos', cancel=kind == 'cancelled',
                 attendees=[to, *[u.email for u in panel_users]])
    attachment = [{'filename': 'invite.ics', 'content': invite, 'content_type': 'text/calendar; method=' +
                   ('CANCEL' if kind == 'cancelled' else 'REQUEST')}]
    sent_candidate = False
    if to:
        subject, body = candidate_email(interview, application=application, stage_name=stage_name, panel=names, kind=kind)
        sent_candidate = _deliver(to, subject, body, attachments=attachment)
    panel_sent = 0
    for user in panel_users:
        subject, body = panel_email(interview, application=application, stage_name=stage_name, kind=kind)
        panel_sent += bool(_deliver(user.email, subject, body, attachments=attachment))
    return {'candidate': sent_candidate, 'panel': panel_sent}


def new_uid() -> str:
    return secrets.token_hex(16)


# ── Scorecards ──────────────────────────────────────────────────────────────

def validate_scorecard(criteria: list[dict], ratings, recommendation: str, notes: str | None) -> tuple[dict, str | None]:
    from backend.app.utils.sanitize import sanitize_untrusted_text
    if recommendation not in RECOMMENDATIONS:
        raise ValueError('Choose your recommendation.')
    if not isinstance(ratings, dict):
        raise ValueError('Rate each item from 1 to 4.')
    clean = {}
    for c in criteria:
        value = ratings.get(c['id'])
        if value in (None, ''):
            raise ValueError(f'Rate "{c["label"]}" from 1 to 4.')
        try:
            n = int(value)
        except (TypeError, ValueError):
            raise ValueError(f'Rate "{c["label"]}" from 1 to 4.') from None
        if n not in RATING_LABELS:
            raise ValueError(f'Rate "{c["label"]}" from 1 to 4.')
        clean[c['id']] = n
    notes = sanitize_untrusted_text(notes or '').strip()[:5000] or None
    return clean, notes


def may_see_all(member) -> bool:
    return member.can('all_jobs')


def visible_application_ids(db: Session, member, application_ids: list[int]) -> set[int]:
    """Applications whose scorecards this person may read: all for Admins/Recruiters,
    otherwise only those they have already scored."""
    if may_see_all(member):
        return set(application_ids)
    return {r.application_id for r in db.query(Scorecard.application_id).filter(
        Scorecard.user_id == member.user.id, Scorecard.application_id.in_(application_ids or [-1]))}


def summary(cards: list[Scorecard], expected: int) -> dict:
    """Average per criterion and recommendation counts (labels from each card's own criteria)."""
    per: dict[str, list[int]] = {}
    labels: dict[str, str] = {}
    for card in cards:
        for c in card.criteria or []:
            if c['id'] in (card.ratings or {}):
                labels.setdefault(c['id'], c['label'])
                per.setdefault(c['id'], []).append(card.ratings[c['id']])
    values = [v for vs in per.values() for v in vs]
    return {
        'submitted': len(cards), 'expected': expected,
        'average': round(sum(values) / len(values), 1) if values else None,
        'criteria': [{'id': k, 'label': labels[k], 'average': round(sum(v) / len(v), 1)} for k, v in per.items()],
        'recommendations': {r: sum(1 for c in cards if c.recommendation == r) for r in RECOMMENDATIONS},
    }


def card_view(card: Scorecard, users: dict[int, User]) -> dict:
    user = users.get(card.user_id)
    return {'id': card.id, 'interview_id': card.interview_id, 'user_id': card.user_id,
            'name': (user.full_name or user.email.split('@')[0]) if user else 'Former teammate',
            'criteria': card.criteria, 'ratings': card.ratings, 'notes': card.notes,
            'recommendation': card.recommendation, 'submitted_at': card.submitted_at}
