"""Data-subject requests (Legal console > Privacy requests).

A request is received from the person's profile, from the public form (only
counted once the person confirms their email) or logged by staff. The legal
deadline is 30 days from verification and may be extended once.

When a request closes, the requester's email, their message and every token are
wiped; only the type, dates, outcome and a one-way hash stay as proof. Closed
requests are deleted entirely after ``RETENTION_YEARS``.
"""
from datetime import datetime

from sqlalchemy import Column, Date, DateTime, ForeignKey, Index, Integer, String, Text

from backend.app.database import Base


class PrivacyRequest(Base):
    __tablename__ = 'privacy_requests'

    id = Column(Integer, primary_key=True)
    kind = Column(String(20), nullable=False)          # access | erasure | rectification | objection
    source = Column(String(10), nullable=False)        # profile | public | staff
    status = Column(String(24), nullable=False)        # awaiting_verification | verified | in_progress | completed | refused
    user_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL', name='fk_privacy_requests_user'),
                     nullable=True, index=True)
    email = Column(String(255), nullable=True)         # wiped on close
    email_masked = Column(String(255), nullable=True)
    subject_hash = Column(String(64), nullable=True, index=True)
    details = Column(Text, nullable=True)              # the person's own words; wiped on close
    verify_token_hash = Column(String(64), nullable=True, unique=True)
    verify_expires_at = Column(DateTime, nullable=True)
    received_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    verified_at = Column(DateTime, nullable=True)
    due_on = Column(Date, nullable=True)
    extended_at = Column(DateTime, nullable=True)
    extension_reason = Column(String(500), nullable=True)
    owner_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL', name='fk_privacy_requests_owner'),
                      nullable=True, index=True)
    outcome_note = Column(String(1000), nullable=True)  # sent to the person on completion or refusal
    closed_at = Column(DateTime, nullable=True)
    export_token_hash = Column(String(64), nullable=True, unique=True)
    export_expires_at = Column(DateTime, nullable=True)
    export_downloaded_at = Column(DateTime, nullable=True)
    reminded_7_for = Column(Date, nullable=True)
    reminded_2_for = Column(Date, nullable=True)
    created_by = Column(Integer, ForeignKey('users.id', ondelete='SET NULL', name='fk_privacy_requests_creator'),
                        nullable=True)

    __table_args__ = (Index('ix_privacy_requests_status_due', 'status', 'due_on'),)


class PrivacyRequestEvent(Base):
    """Timeline of a request: what happened, when and by whom (no personal data)."""
    __tablename__ = 'privacy_request_events'

    id = Column(Integer, primary_key=True)
    request_id = Column(Integer, ForeignKey('privacy_requests.id', ondelete='CASCADE',
                                            name='fk_privacy_request_events_request'), nullable=False, index=True)
    at = Column(DateTime, default=datetime.utcnow, nullable=False)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL', name='fk_privacy_request_events_user'),
                     nullable=True)
    action = Column(String(30), nullable=False)
    note = Column(String(1000), nullable=True)
