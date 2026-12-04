"""Record and query security events (see models/security_event.py).

Recording never breaks the request it observes: failures are logged and
dropped. Writes use their own short session so a rolled-back request still
leaves its security trail (e.g. a failed sign-in).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import Integer

logger = logging.getLogger(__name__)

EVENTS = {
    'login.success': 'Signed in',
    'login.failed': 'Failed sign-in',
    'login.blocked': 'Sign-in blocked (too many attempts)',
    'login.denied': 'Signed in without access to this portal',
    'signup': 'Candidate sign-up',
    'hr.signup': 'Employer sign-up',
    'password.reset_requested': 'Password reset requested',
    'password.reset_completed': 'Password reset completed',
    'password.reset_email_sent': 'Reset email sent',
    'password.reset_email_failed': 'Reset email failed to send',
    'admin.hr_approved': 'Admin approved an employer',
    'admin.made_hr': 'Admin made a user an employer',
    'admin.made_admin': 'Admin granted admin rights',
    'admin.role_changed': 'Admin changed a governance role',
    'admin.user_deleted': 'Admin deleted a user',
    'admin.job_deleted': 'Admin deleted a job',
    'admin.security_viewed': 'Admin viewed security events',
    'admin.hr_rejected': 'Admin rejected an employer',
    'admin.user_suspended': 'Admin suspended an account',
    'admin.user_unsuspended': 'Admin restored an account',
    'admin.sessions_revoked': 'Admin signed a user out everywhere',
    'admin.password_reset_forced': 'Admin forced a password reset',
    'admin.signup_rule_added': 'Admin added a sign-up rule',
    'admin.signup_rule_removed': 'Admin removed a sign-up rule',
    'admin.role_invited': 'Admin invited someone to a staff role',
    'admin.role_invite_cancelled': 'Admin cancelled a staff invitation',
    'staff.invite_accepted': 'Staff invitation accepted',
    'staff.invite_declined': 'Staff invitation declined',
    'legal.published': 'Legal document published',
    'admin.ip_blocked': 'Admin blocked an IP address',
    'admin.ip_unblocked': 'Admin unblocked an IP address',
    'admin.ip_lockout_lifted': 'Admin lifted an automatic IP lockout',
    'admin.duplicate_dismissed': 'Admin marked accounts as not duplicates',
    'admin.exported': 'Admin exported data',
    'admin.jobs_cleared': 'Admin cleared scraped jobs',
    'admin.support_replied': 'Admin answered a support request',
    'login.new_country': 'Sign-in from a new country',
    'signup.rejected': 'Sign-up rejected',
    'mfa.enabled': 'Two-step verification turned on',
    'mfa.disabled': 'Two-step verification turned off',
    'mfa.recovery_codes_reset': 'New recovery codes generated',
    'alert.sent': 'Security alert emailed to the owner',
}
CATEGORIES = {
    'signins': ('login.success', 'login.new_country'),
    'failures': ('login.failed', 'login.blocked', 'login.denied', 'signup.rejected'),
    'signups': ('signup', 'hr.signup', 'signup.rejected'),
    'account': ('password.reset_requested', 'password.reset_email_sent', 'password.reset_email_failed', 'password.reset_completed',
                'mfa.enabled', 'mfa.disabled', 'mfa.recovery_codes_reset', 'staff.invite_accepted', 'staff.invite_declined'),
}
FAILURE_EVENTS = ('login.failed', 'login.blocked', 'login.denied')
SUSPICIOUS_FAILURES = 5          # failed sign-ins from one IP within the window


def _session():
    from backend.app import database
    return database.SessionLocal()


def record(event: str, request=None, *, user=None, email: str | None = None, portal: str | None = None,
           details: dict | None = None) -> None:
    from backend.app.core.client_ip import client_ip
    from backend.app.core.geoip import locate
    from backend.app.core.network_intel import clean_timezone
    from backend.app.models.security_event import SecurityEvent
    try:
        ip = client_ip(request) if request is not None else None
        agent = (request.headers.get('user-agent') or '')[:255] if request is not None else None
        tz = clean_timezone(request.headers.get('x-client-timezone')) if request is not None else None
        if tz:
            details = {**(details or {}), 'tz': tz}
        row = SecurityEvent(ts=datetime.utcnow(), event=event[:40], portal=portal,
                            user_id=getattr(user, 'id', None),
                            email=(email or getattr(user, 'email', None) or '').strip().lower()[:255] or None,
                            ip=(ip or None) and ip[:64], user_agent=agent or None, details=details or None,
                            **locate(ip))
        db = _session()
        try:
            db.add(row)
            db.commit()
        finally:
            db.close()
    except Exception as exc:
        logger.error('security_event_write_failed event=%s error_type=%s', event, type(exc).__name__)
        return
    try:
        from backend.app.core.metrics import SECURITY_EVENTS
        SECURITY_EVENTS.labels(event=event).inc()
    except Exception:
        pass


def _timezone(e) -> str | None:
    return (e.details or {}).get('tz') if isinstance(e.details, dict) else None


def _serialize(e) -> dict:
    from backend.app.core.network_intel import describe, tz_mismatch
    location = ', '.join(p for p in (e.city, e.region, e.country) if p) or None
    tz = _timezone(e)
    return {'id': e.id, 'ts': e.ts.isoformat() + 'Z', 'event': e.event, 'label': EVENTS.get(e.event, e.event),
            'portal': e.portal, 'user_id': e.user_id, 'email': e.email, 'ip': e.ip,
            'country_code': e.country_code, 'location': location, 'user_agent': e.user_agent,
            'details': e.details, 'network': describe(e.ip), 'timezone': tz,
            'timezone_mismatch': tz_mismatch(tz, e.country_code)}


def _hosting_ips(query) -> list[str]:
    """Distinct IPs in a (filtered) query whose network is a VPN or hosting provider."""
    from backend.app.core.network_intel import network_type
    from backend.app.models.security_event import SecurityEvent
    ips = [ip for (ip,) in query.with_entities(SecurityEvent.ip).distinct().filter(SecurityEvent.ip.isnot(None)).limit(20000)]
    return [ip for ip in ips if network_type(ip) == 'hosting']


def _filtered(db, *, event=None, category=None, q=None, ip=None, user_id=None, network=None):
    from backend.app.models.security_event import SecurityEvent
    query = db.query(SecurityEvent)
    if event:
        query = query.filter(SecurityEvent.event == event)
    elif not category:   # views of the log itself live in the audit log, not the main feed
        query = query.filter(SecurityEvent.event != 'admin.security_viewed')
    if category == 'admin':
        query = query.filter(SecurityEvent.event.like('admin.%'), SecurityEvent.event != 'admin.security_viewed')
    elif category == 'audit':
        query = query.filter(SecurityEvent.event.like('admin.%') | (SecurityEvent.event == 'alert.sent'))
    elif category in CATEGORIES:
        query = query.filter(SecurityEvent.event.in_(CATEGORIES[category]))
    if user_id:
        query = query.filter(SecurityEvent.user_id == user_id)
    if ip:
        query = query.filter(SecurityEvent.ip == ip.strip())
    if q:
        term = f'%{q.strip().lower()}%'
        query = query.filter(SecurityEvent.email.ilike(term) | SecurityEvent.ip.ilike(term) |
                             SecurityEvent.country.ilike(term) | SecurityEvent.city.ilike(term))
    if network == 'hosting':
        query = query.filter(SecurityEvent.ip.in_(_hosting_ips(query) or ['-']))
    return query


def list_events(db, *, event: str | None = None, category: str | None = None, q: str | None = None,
                ip: str | None = None, user_id: int | None = None, limit: int = 100,
                before_id: int | None = None, network: str | None = None) -> list[dict]:
    from backend.app.models.security_event import SecurityEvent
    query = _filtered(db, event=event, category=category, q=q, ip=ip, user_id=user_id, network=network)
    if before_id:
        query = query.filter(SecurityEvent.id < before_id)
    return [_serialize(e) for e in query.order_by(SecurityEvent.id.desc()).limit(max(1, min(limit, 500)))]


def ip_review(db, ip: str, now: datetime | None = None) -> dict:
    """Everything retained about one IP address: when it was seen, where from,
    what it did, and which accounts it tried (for the owner's investigation)."""
    from sqlalchemy import func
    from backend.app.models.security_event import SecurityEvent
    now = now or datetime.utcnow()
    rows = db.query(SecurityEvent).filter(SecurityEvent.ip == ip, SecurityEvent.event != 'admin.security_viewed')
    first, last = rows.with_entities(func.min(SecurityEvent.ts), func.max(SecurityEvent.ts)).one()
    located = rows.filter(SecurityEvent.country.isnot(None)).order_by(SecurityEvent.id.desc()).first()
    since = now - timedelta(hours=24)
    by_event = dict(rows.with_entities(SecurityEvent.event, func.count(SecurityEvent.id))
                    .group_by(SecurityEvent.event).all())
    from backend.app.core.network_intel import describe, tz_mismatch
    recent = rows.order_by(SecurityEvent.id.desc()).limit(200).all()
    timezones = sorted({tz for tz in (_timezone(e) for e in recent) if tz})
    country_code = located.country_code if located else None
    accounts = []
    for email, failed, ok, last_seen, user_id in (
            rows.filter(SecurityEvent.email.isnot(None), ~SecurityEvent.event.like('admin.%'))
            .with_entities(SecurityEvent.email,
                           func.sum(func.cast(SecurityEvent.event.in_(FAILURE_EVENTS), Integer)),
                           func.sum(func.cast(SecurityEvent.event == 'login.success', Integer)),
                           func.max(SecurityEvent.ts), func.max(SecurityEvent.user_id))
            .group_by(SecurityEvent.email).order_by(func.max(SecurityEvent.ts).desc()).limit(50)):
        accounts.append({'email': email, 'failed': int(failed or 0), 'signed_in': int(ok or 0),
                         'last_seen': last_seen.isoformat() + 'Z', 'user_id': user_id, 'known': user_id is not None})
    return {
        'ip': ip,
        'first_seen': first.isoformat() + 'Z' if first else None,
        'last_seen': last.isoformat() + 'Z' if last else None,
        'location': ', '.join(p for p in (located.city, located.region, located.country) if p) if located else None,
        'network': describe(ip),
        'timezones': [{'timezone': tz, 'mismatch': tz_mismatch(tz, country_code)} for tz in timezones],
        'failures_24h': rows.filter(SecurityEvent.ts >= since, SecurityEvent.event.in_(FAILURE_EVENTS)).count(),
        'sign_ins': by_event.get('login.success', 0),
        'failures': sum(by_event.get(e, 0) for e in FAILURE_EVENTS),
        'sign_ups': by_event.get('signup', 0) + by_event.get('hr.signup', 0),
        'rejected_sign_ups': by_event.get('signup.rejected', 0),
        'accounts': accounts,
        'events': [_serialize(e) for e in recent[:50]],
        'retention_days': retention_days(),
    }


def recent_failed_emails(db, ip: str, seconds: int) -> list[str]:
    from backend.app.models.security_event import SecurityEvent
    since = datetime.utcnow() - timedelta(seconds=seconds)
    return [e for (e,) in db.query(SecurityEvent.email).distinct()
            .filter(SecurityEvent.ip == ip, SecurityEvent.ts >= since, SecurityEvent.event.in_(FAILURE_EVENTS),
                    SecurityEvent.email.isnot(None))]


def summary(db, now: datetime | None = None) -> dict:
    from sqlalchemy import func
    from backend.app.core.geoip import available
    from backend.app.core import network_intel
    from backend.app.models.security_event import SecurityEvent
    now = now or datetime.utcnow()
    since = now - timedelta(hours=24)
    recent = db.query(SecurityEvent).filter(SecurityEvent.ts >= since)

    def count(*events):
        return recent.filter(SecurityEvent.event.in_(events)).count()

    suspicious = (db.query(SecurityEvent.ip, func.count(SecurityEvent.id), func.max(SecurityEvent.ts),
                           func.max(SecurityEvent.country), func.count(func.distinct(SecurityEvent.email)))
                  .filter(SecurityEvent.ts >= since, SecurityEvent.event.in_(FAILURE_EVENTS),
                          SecurityEvent.ip.isnot(None))
                  .group_by(SecurityEvent.ip)
                  .having(func.count(SecurityEvent.id) >= SUSPICIOUS_FAILURES)
                  .order_by(func.count(SecurityEvent.id).desc()).limit(20).all())
    countries = (db.query(SecurityEvent.country, func.count(SecurityEvent.id))
                 .filter(SecurityEvent.ts >= since, SecurityEvent.event == 'login.success',
                         SecurityEvent.country.isnot(None))
                 .group_by(SecurityEvent.country).order_by(func.count(SecurityEvent.id).desc()).limit(8).all())
    return {
        'window_hours': 24,
        'sign_ins': count('login.success'),
        'failed_sign_ins': count(*FAILURE_EVENTS),
        'sign_ups': count('signup', 'hr.signup'),
        'unique_ips': recent.filter(SecurityEvent.ip.isnot(None)).with_entities(func.count(func.distinct(SecurityEvent.ip))).scalar() or 0,
        'admin_actions': recent.filter(SecurityEvent.event.like('admin.%'), SecurityEvent.event != 'admin.security_viewed').count(),
        'suspicious_ips': [{'ip': ip, 'failures': n, 'last_seen': last.isoformat() + 'Z', 'country': country, 'accounts': accounts,
                            'network': network_intel.describe(ip)}
                           for ip, n, last, country, accounts in suspicious],
        'hosting_sign_ups': len(_hosting_ips(recent.filter(SecurityEvent.event.in_(('signup', 'hr.signup'))))),
        'hosting_sign_ins': len(_hosting_ips(recent.filter(SecurityEvent.event == 'login.success'))),
        'top_countries': [{'country': c, 'sign_ins': n} for c, n in countries],
        'geolocation_enabled': available(),
        'network_lookup_enabled': network_intel.available(),
        'retention_days': retention_days(),
        'event_types': EVENTS,
    }


def retention_days() -> int:
    import os
    try:
        return max(1, int(os.getenv('SECURITY_EVENT_RETENTION_DAYS', '90')))
    except ValueError:
        return 90


def csv_rows(db, *, event=None, category=None, q=None, ip=None, user_id=None, limit: int = 10000, network=None):
    from backend.app.core.network_intel import describe
    from backend.app.models.security_event import SecurityEvent
    yield ['time_utc', 'event', 'description', 'portal', 'account', 'ip', 'country', 'region', 'city',
           'network_type', 'network_owner', 'asn', 'browser_time_zone', 'user_agent', 'details']
    import json
    query = _filtered(db, event=event, category=category, q=q, ip=ip, user_id=user_id, network=network)
    for e in query.order_by(SecurityEvent.id.desc()).limit(max(1, min(limit, 50000))):
        net = describe(e.ip) or {}
        yield [e.ts.isoformat() + 'Z', e.event, EVENTS.get(e.event, e.event), e.portal or '', e.email or '',
               e.ip or '', e.country or '', e.region or '', e.city or '', net.get('label') or '', net.get('org') or '',
               net.get('asn') or '', _timezone(e) or '', e.user_agent or '', json.dumps(e.details) if e.details else '']
