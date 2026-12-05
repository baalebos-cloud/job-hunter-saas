"""Job offers made to applicants.

Each revision is a new row (``version`` 1, 2, ...); the row it replaces is marked
``revised`` and kept, so every version stays on record. At most one offer per
application is open (draft, awaiting_approval or sent) at a time.

Status: draft -> (awaiting_approval) -> sent -> accepted | declined | expired,
or withdrawn / revised at any open point. Only the candidate accepts or declines.
"""
from datetime import datetime

from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, Numeric, String, Text

from backend.app.database import Base

OPEN_STATUSES = ('draft', 'awaiting_approval', 'sent')


class Offer(Base):
    __tablename__ = 'offers'

    id = Column(Integer, primary_key=True)
    application_id = Column(Integer, ForeignKey('applications.id', ondelete='CASCADE'), nullable=False, index=True)
    job_id = Column(Integer, ForeignKey('jobs.id', ondelete='CASCADE'), nullable=False, index=True)
    version = Column(Integer, nullable=False, default=1)
    status = Column(String(20), nullable=False, default='draft', index=True)
    title = Column(String(200), nullable=False)
    pay_amount = Column(Numeric(14, 2), nullable=False)
    currency = Column(String(3), nullable=False)                   # ISO 4217
    pay_period = Column(String(10), nullable=False)                # year | month | week | day | hour
    start_date = Column(Date, nullable=False)
    expires_on = Column(Date, nullable=False)                      # last day to respond (end of day UTC)
    message = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    submitted_by = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)   # asked for approval
    approved_by = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    sent_by = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    sent_at = Column(DateTime, nullable=True)
    responded_at = Column(DateTime, nullable=True)
    response_note = Column(Text, nullable=True)                    # optional note from the candidate
    closed_by = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)      # withdrew / revised
    closed_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
