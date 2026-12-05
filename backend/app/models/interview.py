"""Interviews booked for applications and the scorecards interviewers fill in.

An interview belongs to one application and one interview stage of the job's plan.
Each interviewer on the panel fills in one scorecard: a 1-4 rating per criterion of
the stage, notes and a recommendation. Scores never move or decline a candidate.
"""
from datetime import datetime

from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint

from backend.app.database import Base


class Interview(Base):
    __tablename__ = 'interviews'

    id = Column(Integer, primary_key=True)
    uid = Column(String(40), nullable=False, unique=True)              # calendar UID, stable across updates
    application_id = Column(Integer, ForeignKey('applications.id', ondelete='CASCADE'), nullable=False, index=True)
    job_id = Column(Integer, ForeignKey('jobs.id', ondelete='CASCADE'), nullable=False, index=True)
    stage_id = Column(Integer, ForeignKey('interview_stages.id', ondelete='SET NULL'), nullable=True, index=True)
    starts_at = Column(DateTime, nullable=False, index=True)           # UTC
    duration_minutes = Column(Integer, nullable=False, default=45)
    timezone = Column(String(64), nullable=False, default='UTC')       # how times are shown in emails
    location_kind = Column(String(10), nullable=False, default='video')  # video | phone | onsite
    location = Column(String(300), nullable=True)                      # meeting link or address
    message = Column(Text, nullable=True)                              # note for the candidate
    status = Column(String(12), nullable=False, default='scheduled')   # scheduled | cancelled
    sequence = Column(Integer, nullable=False, default=0)              # calendar update counter
    created_by = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class InterviewPanelist(Base):
    __tablename__ = 'interview_panelists'
    __table_args__ = (UniqueConstraint('interview_id', 'user_id', name='uq_interview_panelist'),)

    id = Column(Integer, primary_key=True)
    interview_id = Column(Integer, ForeignKey('interviews.id', ondelete='CASCADE'), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)


class Scorecard(Base):
    __tablename__ = 'scorecards'
    __table_args__ = (UniqueConstraint('interview_id', 'user_id', name='uq_scorecard_interviewer'),)

    id = Column(Integer, primary_key=True)
    interview_id = Column(Integer, ForeignKey('interviews.id', ondelete='CASCADE'), nullable=False, index=True)
    application_id = Column(Integer, ForeignKey('applications.id', ondelete='CASCADE'), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    ratings = Column(JSON, nullable=False, default=dict)               # {criterion_id: 1..4}
    criteria = Column(JSON, nullable=False, default=list)              # the criteria as they were when scored
    notes = Column(Text, nullable=True)
    recommendation = Column(String(12), nullable=False)                # strong_no | no | yes | strong_yes
    submitted_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
