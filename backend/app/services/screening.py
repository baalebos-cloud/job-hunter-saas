"""Screening: must-have answers (knockouts), automatic decline with a 24-hour undo,
rejection email templates and the requirement breakdown shown to employers.

Rules people can audit and explain:
- A knockout is an answer the employer marked as required for the job (for example
  "Authorised to work in the UK: Yes" or "Years of experience: at least 3"). Only the
  candidate's own answer is compared; no AI, resume score or inference is involved.
- Applications that miss a must-have are flagged. They are declined automatically
  only when the employer switched that on for the job, and even then the decline
  email waits 24 hours so a person can undo it.
- A match score or an ATS readability score never declines anyone.
"""
from __future__ import annotations

import html
import re
import secrets
from datetime import datetime, timedelta

MAX_RULES = 10
UNDO_WINDOW = timedelta(hours=24)
KNOCKOUT_TYPES = ('yes_no', 'single_choice', 'number')
MAX_TEMPLATES = 10
PLACEHOLDERS = ('first_name', 'job_title', 'company')
DEFAULT_TEMPLATE = {
    'id': 'default',
    'name': 'Standard',
    'subject': 'Your application for {job_title} at {company}',
    'body': ('Hi {first_name},\n\nThank you for applying for the {job_title} role at {company} and for the time you '
             'spent on your application.\n\nAfter careful review, we have decided not to move forward with your '
             'application for this role. This decision is specific to this vacancy, and we encourage you to apply '
             'for future roles that match your experience.\n\nWe wish you every success in your search.\n\n'
             'The {company} hiring team'),
}
_TEMPLATE_ID = re.compile(r'^t_[a-z0-9]{6,16}$')


# ── Knockout rules ───────────────────────────────────────────────────────────

def normalize_rules(form: dict, raw) -> dict:
    """{field_id: rule} with rule {'equals': 'yes'|'no'}, {'in': [options]} or {'min': n}.
    Only required yes/no, one-choice and number fields can be must-haves."""
    from backend.app.services.application_form import NUMBER_RANGES, fields_for
    if not raw:
        return {}
    if not isinstance(raw, dict):
        raise ValueError('Must-have answers are not valid.')
    fields = {f['id']: f for f in fields_for(form)}
    rules = {}
    for field_id, rule in raw.items():
        if not rule:
            continue
        field = fields.get(field_id)
        if field is None:
            raise ValueError('A must-have answer refers to a question that is not on the form.')
        label = field['label']
        if field['type'] not in KNOCKOUT_TYPES:
            raise ValueError(f'"{label}": only yes/no, one-choice and number questions can be must-haves.')
        if not field['required']:
            raise ValueError(f'"{label}": make the question required before marking a must-have answer.')
        if not isinstance(rule, dict):
            raise ValueError(f'"{label}": the must-have answer is not valid.')
        if field['type'] == 'yes_no':
            if rule.get('equals') not in ('yes', 'no'):
                raise ValueError(f'"{label}": choose Yes or No as the must-have answer.')
            rules[field_id] = {'equals': rule['equals']}
        elif field['type'] == 'single_choice':
            picked = [o for o in field['options'] if o in (rule.get('in') or [])]
            if not picked or len(picked) == len(field['options']):
                raise ValueError(f'"{label}": choose which answers are acceptable (not all of them).')
            rules[field_id] = {'in': picked}
        else:
            try:
                minimum = float(rule.get('min'))
            except (TypeError, ValueError):
                raise ValueError(f'"{label}": enter the minimum number.') from None
            low, high = NUMBER_RANGES.get(field_id, (0, 1_000_000_000))
            if not low < minimum <= high:
                raise ValueError(f'"{label}": the minimum must be above {low:,} and at most {high:,}.')
            rules[field_id] = {'min': int(minimum) if minimum.is_integer() else round(minimum, 2)}
    if len(rules) > MAX_RULES:
        raise ValueError(f'Mark up to {MAX_RULES} must-have answers per job.')
    return rules


def describe_rule(rule: dict) -> str:
    if 'equals' in rule:
        return 'Yes' if rule['equals'] == 'yes' else 'No'
    if 'in' in rule:
        return ' or '.join(rule['in'])
    return f'at least {rule["min"]:,}'


def _passes(rule: dict, value) -> bool:
    if value is None:
        return False
    if 'equals' in rule:
        return value == rule['equals']
    if 'in' in rule:
        return value in rule['in']
    try:
        return float(value) >= float(rule['min'])
    except (TypeError, ValueError):
        return False


def evaluate(form: dict, snapshot: list[dict]) -> dict:
    """Compare the candidate's own answers with the job's must-haves."""
    from backend.app.services.application_form import fields_for
    rules = form.get('knockouts') or {}
    answers = {a['id']: a for a in snapshot or []}
    labels = {f['id']: f['label'] for f in fields_for(form)}
    failed = []
    for field_id, rule in rules.items():
        answer = answers.get(field_id)
        value = answer['value'] if answer else None
        if not _passes(rule, value):
            failed.append({'id': field_id, 'label': answer['label'] if answer else labels.get(field_id, 'A required question'),
                           'expected': describe_rule(rule),
                           'answer': {'yes': 'Yes', 'no': 'No'}.get(value, value) if value is not None else 'Not answered'})
    return {'checked': len(rules), 'passed': not failed, 'failed': failed}


# ── Requirement breakdown (from the tailoring analysis) ─────────────────────

def requirement_breakdown(analysis: dict | None) -> list[dict] | None:
    """Which of the job's requirements the resume shows. Labels and match type only:
    the employer reads the resume itself for the evidence."""
    items = (analysis or {}).get('requirements')
    if not isinstance(items, list):
        return None
    out = []
    for item in items[:40]:
        if isinstance(item, dict) and item.get('requirement'):
            out.append({'requirement': str(item['requirement'])[:160],
                        'priority': 'preferred' if item.get('priority') == 'preferred' else 'required',
                        'matched': bool(item.get('matched')),
                        'match': item.get('match') if item.get('match') in ('exact', 'equivalent') else None})
    return out


# ── Rejection templates ─────────────────────────────────────────────────────

def _clean(value, limit: int) -> str:
    from backend.app.utils.sanitize import sanitize_untrusted_text
    return sanitize_untrusted_text(value or '')[:limit].strip()


def templates_of(company) -> list[dict]:
    stored = getattr(company, 'rejection_templates', None) if company else None
    return stored if isinstance(stored, list) and stored else [dict(DEFAULT_TEMPLATE)]


def normalize_templates(raw) -> list[dict]:
    if not isinstance(raw, list) or not raw:
        raise ValueError('Keep at least one rejection email template.')
    if len(raw) > MAX_TEMPLATES:
        raise ValueError(f'Keep up to {MAX_TEMPLATES} templates.')
    out, ids, names = [], set(), set()
    for n, t in enumerate(raw, 1):
        if not isinstance(t, dict):
            raise ValueError(f'Template {n} is not valid.')
        name, subject, body = _clean(t.get('name'), 60), _clean(t.get('subject'), 150), _clean(t.get('body'), 4000)
        if len(name) < 2 or name.casefold() in names:
            raise ValueError(f'Template {n} needs its own name.')
        if len(subject) < 3 or len(body) < 20:
            raise ValueError(f'Template "{name}" needs a subject and a message of at least 20 characters.')
        for text in (subject, body):
            for key in re.findall(r'{([^{}]*)}', text):
                if key not in PLACEHOLDERS:
                    raise ValueError(f'Template "{name}" uses {{{key}}}. Use only {{first_name}}, {{job_title}} or {{company}}.')
        tid = t.get('id')
        if tid != 'default' and not (isinstance(tid, str) and _TEMPLATE_ID.match(tid)) or tid in ids:
            tid = 't_' + secrets.token_hex(4)
        ids.add(tid)
        names.add(name.casefold())
        out.append({'id': tid, 'name': name, 'subject': subject, 'body': body})
    return out


def render(template: dict, *, first_name: str, job_title: str, company: str) -> tuple[str, str]:
    """Subject and HTML body. Values are escaped; only the three placeholders exist."""
    from backend.app.services.support import _layout
    values = {'first_name': first_name or 'there', 'job_title': job_title or 'the role', 'company': company or 'the employer'}
    fill = lambda text: re.sub(r'{(first_name|job_title|company)}', lambda m: values[m.group(1)], text)  # noqa: E731
    subject = fill(template['subject'])
    paragraphs = ''.join(f'<p style="color:#475569;font-size:14px;line-height:1.6;">{html.escape(p).replace(chr(10), "<br>")}</p>'
                         for p in fill(template['body']).split('\n\n') if p.strip())
    return subject, _layout(f'Update on your application', paragraphs)


# ── Decline and undo ────────────────────────────────────────────────────────

def _first_name(application) -> str:
    name = (application.applicant_details or {}).get('full_name') or (application.user.full_name if application.user else '')
    return (name or '').split()[0] if name else ''


def log(application, action: str, by: int | None, **extra) -> None:
    entries = list(application.decision_log or [])
    entries.append({'at': datetime.utcnow().isoformat() + 'Z', 'action': action, 'by': by, **extra})
    application.decision_log = entries[-50:]


def decline(application, *, by: int | None, reason: str, template: dict | None, delay: timedelta | None = None,
            now: datetime | None = None) -> None:
    """Mark the application declined. With a template, the email is queued: sent at once
    by a person's decision (``delay`` None) or after the undo window for automatic declines."""
    now = now or datetime.utcnow()
    application.status = 'rejected'
    application.declined_at = now
    application.decline_reason = reason
    application.decline_email_sent_at = None
    if template:
        job = application.job
        subject, body = render(template, first_name=_first_name(application),
                               job_title=job.title if job else '', company=job.company if job else '')
        application.decline_email = {'subject': subject, 'html': body, 'template_id': template.get('id')}
        application.decline_email_due_at = now + (delay or timedelta(0))
    else:
        application.decline_email = None
        application.decline_email_due_at = None
    log(application, 'declined', by, reason=reason, email=bool(template),
        **({'email_after': application.decline_email_due_at.isoformat() + 'Z'} if template and delay else {}))


def undo_decline(application, *, by: int | None) -> bool:
    """Reverse a decline. Returns False when the decline email had already been sent
    (the application is still restored; the candidate already has the email)."""
    already_sent = application.decline_email_sent_at is not None
    application.status = 'submitted_internal'
    application.declined_at = application.decline_reason = None
    application.decline_email = application.decline_email_due_at = None
    log(application, 'decline_undone', by, email_already_sent=already_sent)
    return not already_sent


def pending_for_candidate(application, now: datetime | None = None) -> bool:
    """An automatic decline still inside its undo window is not shown to the candidate yet."""
    now = now or datetime.utcnow()
    return (application.status == 'rejected' and application.decline_reason == 'knockout'
            and application.decline_email_sent_at is None and application.declined_at is not None
            and application.declined_at + UNDO_WINDOW > now)


def reactivate(application, *, by: int | None, status: str) -> None:
    """A declined application moved back into the pipeline: an unsent decline email is cancelled."""
    if application.status == 'rejected' or application.declined_at:
        sent = application.decline_email_sent_at is not None
        application.declined_at = application.decline_reason = None
        application.decline_email = application.decline_email_due_at = None
        log(application, 'reactivated', by, email_already_sent=sent)
    application.status = status


def send_due(db, now: datetime | None = None, limit: int = 50, ids: list[int] | None = None) -> int:
    """Send decline emails whose time has come. Safe to run often; never raises."""
    from backend.app.models.application import Application
    from backend.app.services.support import _deliver
    now = now or datetime.utcnow()
    query = db.query(Application).filter(Application.status == 'rejected', Application.decline_email_due_at.isnot(None),
                                         Application.decline_email_due_at <= now,
                                         Application.decline_email_sent_at.is_(None))
    if ids is not None:
        query = query.filter(Application.id.in_(ids or [-1]))
    due = query.order_by(Application.decline_email_due_at).limit(limit).all()
    sent = 0
    for application in due:
        email = application.decline_email or {}
        to = (application.applicant_details or {}).get('email') or (application.user.email if application.user else None)
        if not to or not email.get('subject'):
            application.decline_email_due_at = None
            continue
        if _deliver(to, email['subject'], email.get('html') or ''):
            application.decline_email_sent_at = now
            log(application, 'decline_email_sent', None)
            sent += 1
    db.commit()
    return sent


def candidate_status(application) -> str:
    """The status a candidate sees: an automatic decline stays "received" during the undo window."""
    return 'submitted_internal' if pending_for_candidate(application) else application.status
