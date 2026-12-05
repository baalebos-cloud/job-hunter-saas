"""Hiring reports for the employer portal: totals only, never a person's details.

Everything here is computed from what the system records: applications (and where
they came from, when that was recorded), the stage moves in each application's
decision log, declines, offers, interviews and scorecards. Nothing is estimated.
Where data was not recorded (for example the source of applications sent before
sources were recorded), the report says so instead of guessing.
"""
from __future__ import annotations

import re
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from backend.app.models.application import Application
from backend.app.models.company import InterviewStage
from backend.app.models.interview import Interview, InterviewPanelist, Scorecard
from backend.app.models.job import Job
from backend.app.models.offer import Offer
from backend.app.services import offers as of

PERIODS = {30: 'Last 30 days', 90: 'Last 90 days', 365: 'Last 12 months', 0: 'All time'}
SCORECARD_GRACE = timedelta(hours=48)       # a scorecard is on time within 48 hours of the interview ending
TOP_SOURCES = 8
SOURCE_LABELS = {None: 'Not recorded', 'direct': 'Baalebos (no tag or referring site)'}


def clean_source(raw: str | None) -> str:
    """A short, safe source label: the utm_source tag or a referring site's host name."""
    text = (raw or '').strip().lower()
    text = re.sub(r'^[a-z]+://', '', text).split('/')[0].split('?')[0]
    text = re.sub(r'^www\.', '', text)
    text = re.sub(r'[^a-z0-9._-]', '', text)[:40]
    return text or 'direct'


def _days(delta: timedelta) -> float:
    return delta.total_seconds() / 86400


def _median(values: list[float]) -> float | None:
    return round(statistics.median(values), 1) if values else None


def _parse(at: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(at.rstrip('Z')) if at else None
    except ValueError:
        return None


def _timeline(app: Application, plan: list[InterviewStage]) -> tuple[list[tuple[int, datetime, datetime]], int]:
    """Completed stays as (stage_id, entered, left), and the furthest plan position reached."""
    by_name = {s.name: s for s in plan}
    by_id = {s.id: s for s in plan}
    stays, furthest = [], 0
    current = plan[0].id if plan else None
    entered = app.created_at
    for entry in app.decision_log or []:
        at = _parse(entry.get('at'))
        if at is None:
            continue
        if entry.get('action') == 'moved':
            nxt = by_name.get(entry.get('stage'))
            if nxt is None:
                continue
            if current is not None and entered is not None and at >= entered:
                stays.append((current, entered, at))
            current, entered = nxt.id, at
            furthest = max(furthest, nxt.position)
        elif entry.get('action') == 'declined' and current is not None and entered is not None and at >= entered:
            stays.append((current, entered, at))
            current = entered = None
    if app.stage_id in by_id:
        furthest = max(furthest, by_id[app.stage_id].position)
    if app.status == 'hired' and plan:
        furthest = plan[-1].position
    return stays, furthest


def build(db: Session, jobs: list[Job], *, days: int, company, single_job: bool, now: datetime | None = None) -> dict:
    now = now or datetime.utcnow()
    since = now - timedelta(days=days) if days else None
    job_ids = [j.id for j in jobs]
    query = db.query(Application).filter(Application.job_id.in_(job_ids or [-1]), Application.submission_method == 'baalebos')
    if since:
        query = query.filter(Application.created_at >= since)
    apps = query.all()
    app_ids = [a.id for a in apps]
    plans: dict[int, list[InterviewStage]] = defaultdict(list)
    for stage in (db.query(InterviewStage).filter(InterviewStage.job_id.in_(job_ids or [-1]))
                  .order_by(InterviewStage.job_id, InterviewStage.position)):
        plans[stage.job_id].append(stage)

    # Funnel and time in stage
    stays_by: dict[str, list[float]] = defaultdict(list)
    furthest_by_app: dict[int, int] = {}
    for app in apps:
        plan = plans.get(app.job_id, [])
        stays, furthest = _timeline(app, plan)
        furthest_by_app[app.id] = furthest
        by_id = {s.id: s for s in plan}
        for stage_id, start, end in stays:
            stage = by_id.get(stage_id)
            if stage:
                key = stage.name if single_job else stage.kind
                stays_by[key].append(_days(end - start))
    hired = [a for a in apps if a.status == 'hired']
    if single_job and jobs:
        plan = plans.get(jobs[0].id, [])
        funnel = []
        for stage in plan:
            reached = sum(1 for a in apps if furthest_by_app[a.id] >= stage.position)
            here = sum(1 for a in apps if a.stage_id == stage.id and a.status not in ('rejected', 'hired'))
            funnel.append({'label': stage.name, 'kind': stage.kind, 'reached': reached, 'here_now': here})
        funnel.append({'label': 'Hired', 'kind': 'hired', 'reached': len(hired), 'here_now': None})
        time_in_stage = [{'label': s.name, 'median_days': _median(stays_by[s.name]), 'count': len(stays_by[s.name])}
                         for s in plan]
    else:
        def reached_kind(app, kind):
            plan = plans.get(app.job_id, [])
            return any(s.kind == kind and s.position <= furthest_by_app[app.id] for s in plan)
        funnel = [{'label': 'Applied', 'kind': 'review', 'reached': len(apps), 'here_now': None},
                  {'label': 'Reached an interview stage', 'kind': 'interview',
                   'reached': sum(1 for a in apps if reached_kind(a, 'interview')), 'here_now': None},
                  {'label': 'Reached the offer stage', 'kind': 'offer',
                   'reached': sum(1 for a in apps if reached_kind(a, 'offer')), 'here_now': None},
                  {'label': 'Hired', 'kind': 'hired', 'reached': len(hired), 'here_now': None}]
        labels = {'review': 'Application review', 'interview': 'Interview stages', 'offer': 'Offer stage'}
        time_in_stage = [{'label': labels[k], 'median_days': _median(stays_by[k]), 'count': len(stays_by[k])}
                         for k in ('review', 'interview', 'offer')]
    for i, row in enumerate(funnel):
        prev = funnel[i - 1]['reached'] if i else None
        row['moved_on_pct'] = round(100 * row['reached'] / prev) if prev else None

    # Offers (every version of offers for these applications)
    offers = db.query(Offer).filter(Offer.application_id.in_(app_ids or [-1])).all()
    status_counts = Counter(of.status_of(o, now.date()) for o in offers)
    sent = [o for o in offers if o.sent_at]
    accepted = {o.application_id: o for o in offers if o.status == 'accepted'}
    answered = status_counts['accepted'] + status_counts['declined'] + status_counts['expired']
    offer_block = {
        'sent': len(sent), 'accepted': status_counts['accepted'], 'declined': status_counts['declined'],
        'expired': status_counts['expired'], 'awaiting_answer': status_counts['sent'],
        'withdrawn_after_sending': sum(1 for o in sent if o.status == 'withdrawn'),
        'replaced_by_new_version': status_counts['revised'],
        'acceptance_pct': round(100 * status_counts['accepted'] / answered) if answered else None,
    }
    hire_days = [_days(accepted[a.id].responded_at - a.created_at) for a in hired
                 if a.id in accepted and accepted[a.id].responded_at and a.created_at]

    # Sources
    sources = Counter(a.source for a in apps)
    ranked = sorted(((k, v) for k, v in sources.items() if k is not None), key=lambda kv: (-kv[1], kv[0]))
    source_rows = [{'label': SOURCE_LABELS.get(k, k), 'count': v} for k, v in ranked[:TOP_SOURCES]]
    other = sum(v for _, v in ranked[TOP_SOURCES:])
    if other:
        source_rows.append({'label': 'Other sources', 'count': other})
    if sources.get(None):
        source_rows.append({'label': SOURCE_LABELS[None], 'count': sources[None]})

    # Declines
    names = {t.get('id'): t.get('name') or 'Template' for t in _templates(company)}
    reasons = Counter()
    for app in apps:
        if app.status != 'rejected':
            continue
        if app.decline_reason == 'knockout':
            reasons['Must-have answer (automatic)'] += 1
        elif app.decline_email and app.decline_email.get('template_id') is not None:
            reasons[f'By a person: {names.get(app.decline_email.get("template_id"), "a template since removed")}'] += 1
        else:
            reasons['By a person, no email sent'] += 1
    decline_rows = [{'label': k, 'count': v} for k, v in reasons.most_common()]

    # Scorecards on time
    interviews = db.query(Interview).filter(Interview.application_id.in_(app_ids or [-1]), Interview.status == 'scheduled').all()
    panel = defaultdict(set)
    for row in db.query(InterviewPanelist).filter(InterviewPanelist.interview_id.in_([i.id for i in interviews] or [-1])):
        panel[row.interview_id].add(row.user_id)
    cards = {(c.interview_id, c.user_id): c for c in
             db.query(Scorecard).filter(Scorecard.interview_id.in_([i.id for i in interviews] or [-1]))}
    on_time = late = missing = not_due = 0
    for interview in interviews:
        due = interview.starts_at + timedelta(minutes=interview.duration_minutes) + SCORECARD_GRACE
        for uid in panel[interview.id]:
            card = cards.get((interview.id, uid))
            if card:
                if card.submitted_at <= due:
                    on_time += 1
                else:
                    late += 1
            elif due < now:
                missing += 1
            else:
                not_due += 1
    due_total = on_time + late + missing

    # Written AI interviews (for applications in the period)
    from backend.app.models.ai_interview import AiInterview
    from backend.app.services import ai_interviews as ai_svc
    ai_counts = Counter(ai_svc.status_of(r, now) for r in
                        db.query(AiInterview).filter(AiInterview.application_id.in_(app_ids or [-1])))
    ai_block = {'sent': sum(ai_counts.values()), 'completed': ai_counts['completed'],
                'asked_for_a_person': ai_counts['opted_out'], 'not_finished_yet': ai_counts['sent'] + ai_counts['in_progress'],
                'expired': ai_counts['expired'], 'cancelled': ai_counts['cancelled']}

    return {
        'period': {'days': days, 'label': PERIODS.get(days, f'Last {days} days'),
                   'from': since.date().isoformat() if since else None, 'to': now.date().isoformat()},
        'scope': {'jobs': len(jobs), 'job_title': jobs[0].title if single_job and jobs else None},
        'applications': len(apps),
        'funnel': funnel,
        'time_to_hire': {'median_days': _median(hire_days), 'hires': len(hire_days)},
        'time_in_stage': time_in_stage,
        'sources': source_rows,
        'declines': decline_rows,
        'offers': offer_block,
        'ai_interviews': ai_block,
        'scorecards': {'on_time': on_time, 'late': late, 'missing': missing, 'not_due_yet': not_due,
                       'on_time_pct': round(100 * on_time / due_total) if due_total else None,
                       'grace_hours': int(SCORECARD_GRACE.total_seconds() // 3600)},
    }


def _templates(company) -> list[dict]:
    from backend.app.services.screening import templates_of
    return templates_of(company)


def csv_rows(report: dict) -> list[list]:
    rows = [['Section', 'Item', 'Value'],
            ['Period', report['period']['label'], f"{report['period']['from'] or 'start'} to {report['period']['to']}"],
            ['Scope', report['scope']['job_title'] or 'All jobs you can see', report['scope']['jobs']],
            ['Applications', 'Received on Baalebos', report['applications']]]
    for r in report['funnel']:
        rows.append(['Funnel', r['label'], r['reached']])
        if r['moved_on_pct'] is not None:
            rows.append(['Funnel', f"{r['label']}: % of previous step", r['moved_on_pct']])
    tth = report['time_to_hire']
    rows.append(['Time to hire', f"Median days (from {tth['hires']} hires)", '' if tth['median_days'] is None else tth['median_days']])
    for r in report['time_in_stage']:
        rows.append(['Time in stage', f"{r['label']}: median days (from {r['count']} completed stays)",
                     '' if r['median_days'] is None else r['median_days']])
    rows += [['Sources', r['label'], r['count']] for r in report['sources']]
    rows += [['Declines', r['label'], r['count']] for r in report['declines']]
    labels = {'sent': 'Offers sent', 'accepted': 'Accepted', 'declined': 'Declined', 'expired': 'Expired',
              'awaiting_answer': 'Awaiting an answer', 'withdrawn_after_sending': 'Withdrawn after sending',
              'replaced_by_new_version': 'Replaced by a new version', 'acceptance_pct': 'Acceptance rate (%)'}
    rows += [['Offers', labels[k], '' if v is None else v] for k, v in report['offers'].items()]
    ai_labels = {'sent': 'Sent', 'completed': 'Completed', 'asked_for_a_person': 'Asked for a person instead',
                 'not_finished_yet': 'Not finished yet', 'expired': 'Expired', 'cancelled': 'Cancelled'}
    rows += [['Written AI interviews', ai_labels[k], v] for k, v in report['ai_interviews'].items()]
    sc = report['scorecards']
    rows += [['Scorecards', f"Submitted within {sc['grace_hours']} hours", sc['on_time']],
             ['Scorecards', 'Submitted late', sc['late']], ['Scorecards', 'Missing', sc['missing']],
             ['Scorecards', 'Not due yet', sc['not_due_yet']],
             ['Scorecards', 'On time (%)', '' if sc['on_time_pct'] is None else sc['on_time_pct']]]
    return rows
