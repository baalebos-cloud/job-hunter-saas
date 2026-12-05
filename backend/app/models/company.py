"""Employer workspaces (the ATS foundation).

A company is created when an employer signs up; its first person is its Admin.
The Admin invites teammates by email with a role:

* ``admin``          everything, including the team and company settings
* ``recruiter``      every job and candidate; posts and edits jobs
* ``hiring_manager`` only jobs they are on the hiring team for; can move candidates
* ``interviewer``    only the applicants they are booked to interview; fills in their own scorecards

A person belongs to one company. Invite links are single-use, stored hashed and
expire after ``INVITE_DAYS``.
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String, UniqueConstraint

from backend.app.database import Base

ROLES = ('admin', 'recruiter', 'hiring_manager', 'interviewer')
JOB_ROLES = ('recruiter', 'coordinator', 'hiring_manager', 'interviewer')
INVITE_DAYS = 7
MAX_MEMBERS = 50          # people (active or invited) per company

# Interview plans: every job starts from its company's default plan (or this one).
DEFAULT_STAGES = ['Application review', 'Phone screen', 'Interview', 'Offer']
STAGE_KINDS = ('review', 'interview', 'offer')       # first is always review, last always offer
MAX_STAGES = 15
JOB_STATUSES = ('draft', 'open', 'closed')
EMPLOYMENT_TYPES = ('Full-time', 'Part-time', 'Contract', 'Internship', 'Temporary')


class Company(Base):
    __tablename__ = 'companies'

    id = Column(Integer, primary_key=True)
    name = Column(String(200), nullable=False)
    website = Column(String(255), nullable=True)
    country = Column(String(100), nullable=True)
    created_by = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    # Set when Baalebos approves the employer; teammates can only be invited after that.
    approved_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    # Names of the middle stages new jobs start with (first and last are fixed). None = DEFAULT_STAGES.
    default_stages = Column(JSON, nullable=True)
    # Rejection email templates [{id, name, subject, body}]; None = the built-in standard one.
    rejection_templates = Column(JSON, nullable=True)
    # When True, an offer drafted by a Recruiter needs an Admin's approval before it is sent.
    offer_approval_required = Column(Boolean, nullable=False, default=False, server_default='false')
    # Written AI screening interviews (services/ai_interviews.py). Off until a company Admin turns them on.
    ai_interviews_enabled = Column(Boolean, nullable=False, default=False, server_default='false')


class CompanyMember(Base):
    __tablename__ = 'company_members'
    __table_args__ = (UniqueConstraint('company_id', 'email_canonical', name='uq_company_member_email'),)

    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey('companies.id', ondelete='CASCADE'), nullable=False, index=True)
    # Set once the invite is accepted. One company per person.
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=True, unique=True)
    email = Column(String(255), nullable=False)
    email_canonical = Column(String(255), nullable=False, index=True)
    role = Column(String(20), nullable=False, default='recruiter')
    status = Column(String(10), nullable=False, default='invited')        # invited | active
    token_hash = Column(String(64), nullable=True, unique=True)
    invited_by = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
    invited_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    expires_at = Column(DateTime, nullable=True)
    accepted_at = Column(DateTime, nullable=True)

    @property
    def expired(self) -> bool:
        return self.status == 'invited' and (self.expires_at is None or self.expires_at < datetime.utcnow())


class JobTeamMember(Base):
    """The hiring team of one job: who works on it and in which capacity."""
    __tablename__ = 'job_team_members'
    __table_args__ = (UniqueConstraint('job_id', 'user_id', name='uq_job_team_user'),)

    id = Column(Integer, primary_key=True)
    job_id = Column(Integer, ForeignKey('jobs.id', ondelete='CASCADE'), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False, index=True)
    role = Column(String(20), nullable=False)
    added_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class Department(Base):
    __tablename__ = 'departments'
    __table_args__ = (UniqueConstraint('company_id', 'name', name='uq_department_name'),)

    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey('companies.id', ondelete='CASCADE'), nullable=False, index=True)
    name = Column(String(80), nullable=False)


class Office(Base):
    __tablename__ = 'offices'
    __table_args__ = (UniqueConstraint('company_id', 'name', name='uq_office_name'),)

    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey('companies.id', ondelete='CASCADE'), nullable=False, index=True)
    name = Column(String(80), nullable=False)            # e.g. "Lagos", "London", "Remote"
    country = Column(String(80), nullable=True)


class InterviewStage(Base):
    """One step of a job's interview plan, in order (position 0 = first)."""
    __tablename__ = 'interview_stages'

    id = Column(Integer, primary_key=True)
    job_id = Column(Integer, ForeignKey('jobs.id', ondelete='CASCADE'), nullable=False, index=True)
    name = Column(String(60), nullable=False)
    position = Column(Integer, nullable=False)
    kind = Column(String(20), nullable=False, default='interview')   # review | interview | offer
    scorecard = Column(JSON, nullable=True)       # [{id, label}] criteria interviewers rate 1-4 (interview stages)
