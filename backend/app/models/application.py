from sqlalchemy import Index, text, Column, Integer, String, DateTime, ForeignKey, Float, JSON
from sqlalchemy.orm import relationship
from datetime import datetime
from backend.app.database import Base

class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (Index("ix_applications_user_created", "user_id", text("created_at DESC")),
                      Index("ix_applications_job_status", "job_id", "status"))

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    job_id = Column(Integer, ForeignKey("jobs.id"), nullable=False)
    status = Column(String, default="pending")
    created_at = Column(DateTime, default=datetime.utcnow)
    ats_score = Column(Float, nullable=True)
    resume_id = Column(Integer, ForeignKey("resumes.id"), nullable=True)
    job_snapshot = Column(JSON, nullable=True)
    submission_method = Column(String, nullable=True)
    # Snapshot of what the candidate sent with an application on Baalebos (labels included,
    # so later edits to the job's form never change an application already sent).
    applicant_details = Column(JSON, nullable=True)
    answers = Column(JSON, nullable=True)
    # Where the application sits in the job's interview plan (employer jobs).
    stage_id = Column(Integer, ForeignKey("interview_stages.id", ondelete="SET NULL"), nullable=True, index=True)
    # ATS readability of the resume sent (score, grade, issue labels), for the employer.
    readability = Column(JSON, nullable=True)
    # Screening (services/screening.py): must-have answers checked at apply time, and the
    # job's requirements the resume shows (labels only).
    screening = Column(JSON, nullable=True)
    requirements = Column(JSON, nullable=True)
    # Declines: who/why, and the email to the candidate (sent at once, or after the 24-hour
    # undo window for automatic must-have declines).
    declined_at = Column(DateTime, nullable=True)
    decline_reason = Column(String(20), nullable=True)          # knockout | manual
    decline_email = Column(JSON, nullable=True)
    decline_email_due_at = Column(DateTime, nullable=True, index=True)
    decline_email_sent_at = Column(DateTime, nullable=True)
    decision_log = Column(JSON, nullable=True)
    # Where the applicant came from (utm_source or referring site), recorded at apply time.
    # None for applications sent before this was recorded.
    source = Column(String(40), nullable=True)

    user = relationship("User", back_populates="applications")
    job = relationship("Job", back_populates="applications")
    outreach_messages = relationship("OutreachMessage", back_populates="application")