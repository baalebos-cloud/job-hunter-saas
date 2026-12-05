"""Written AI screening interviews.

An employer sends one to an applicant from a job's AI interview setup. The candidate
answers in text, in their own time, before a deadline. AI may ask one follow-up per
question and picks quotes from the answers for the hiring team; every quote is checked
word for word against what the candidate wrote. Nothing here scores, ranks, moves or
declines anyone.

Status: sent -> in_progress -> completed, or opted_out (the candidate asked for a
person), expired (deadline passed) or cancelled (by the employer).
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String

from backend.app.database import Base

OPEN_STATUSES = ('sent', 'in_progress')


class AiInterview(Base):
    __tablename__ = 'ai_interviews'

    id = Column(Integer, primary_key=True)
    application_id = Column(Integer, ForeignKey('applications.id', ondelete='CASCADE'), nullable=False, index=True)
    job_id = Column(Integer, ForeignKey('jobs.id', ondelete='CASCADE'), nullable=False, index=True)
    stage_id = Column(Integer, ForeignKey('interview_stages.id', ondelete='SET NULL'), nullable=True)
    status = Column(String(12), nullable=False, default='sent', index=True)
    questions = Column(JSON, nullable=False, default=list)       # [{id, text}] as sent
    look_for = Column(JSON, nullable=False, default=list)        # [label] as sent
    follow_ups = Column(Boolean, nullable=False, default=False)
    answers = Column(JSON, nullable=False, default=list)         # [{question_id, answer, follow_up, follow_up_answer}]
    summary = Column(JSON, nullable=True)                        # verified quotes only
    summary_status = Column(String(12), nullable=False, default='none')   # none | pending | ready | unavailable
    deadline_at = Column(DateTime, nullable=False, index=True)   # UTC
    reminded_at = Column(DateTime, nullable=True)
    sent_by = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    sent_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    consent_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    opted_out_at = Column(DateTime, nullable=True)
    closed_by = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    closed_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
