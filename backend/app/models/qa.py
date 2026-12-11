"""AI Evaluation & QA (Team console > QA).

Test cases use made-up resumes and job descriptions only. Findings follow one
status flow: new -> accepted | rejected (owner) -> fixed (owner) -> verified
(analyst retest) -> closed (owner), and a finding can be reopened. Screenshots are
of test data only. No table here holds a real person's resume or account data.
"""
from datetime import datetime

from sqlalchemy import (Boolean, Column, DateTime, Float, ForeignKey, Index, Integer, LargeBinary, String, Text,
                        UniqueConstraint)

from backend.app.database import Base


def _user_fk(table: str, column: str):
    return ForeignKey('users.id', ondelete='SET NULL', name=f'fk_{table}_{column}')


class QaGuidelineAck(Base):
    """A person has read and accepted a version of the QA guidelines."""
    __tablename__ = 'qa_guideline_acks'

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE', name='fk_qa_guideline_acks_user'),
                     nullable=False)
    version = Column(Integer, nullable=False)
    acknowledged_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (UniqueConstraint('user_id', 'version', name='uq_qa_guideline_acks_user_version'),)


class QaTestCase(Base):
    __tablename__ = 'qa_test_cases'

    id = Column(Integer, primary_key=True)
    title = Column(String(160), nullable=False)
    area = Column(String(20), nullable=False)          # see services/qa.py AREAS
    # The focus within a track (services/qa.py CATEGORIES); the track (ai_eval | software_qa) follows from it.
    category = Column(String(20), nullable=False, default='functional')
    regression = Column(Boolean, nullable=False, default=False)   # part of the regression suite
    steps = Column(Text, nullable=False)
    input_resume = Column(Text, nullable=True)         # made-up resume text only
    input_job = Column(Text, nullable=True)            # made-up job description only
    expected = Column(Text, nullable=False)
    pass_rule = Column(String(1000), nullable=False)
    status = Column(String(10), nullable=False, default='active')   # active | retired
    created_by = Column(Integer, _user_fk('qa_test_cases', 'created_by'), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class QaRun(Base):
    __tablename__ = 'qa_runs'

    id = Column(Integer, primary_key=True)
    case_id = Column(Integer, ForeignKey('qa_test_cases.id', ondelete='CASCADE', name='fk_qa_runs_case'),
                     nullable=False, index=True)
    result = Column(String(8), nullable=False)          # pass | fail | blocked
    note = Column(String(2000), nullable=True)
    score = Column(Integer, nullable=True)              # AI Evaluation: output quality 1-5
    response_seconds = Column(Float, nullable=True)     # AI Evaluation: measured time to a result
    build = Column(String(60), nullable=True)           # the release, date or commit that was tested
    is_regression = Column(Boolean, nullable=False, default=False)  # failed after the case's previous run passed
    finding_id = Column(Integer, ForeignKey('qa_findings.id', ondelete='SET NULL', name='fk_qa_runs_finding'),
                        nullable=True)
    run_by = Column(Integer, _user_fk('qa_runs', 'run_by'), nullable=True)
    run_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)


class QaRunCheck(Base):
    """One AI quality rubric check recorded on a run: passed or failed."""
    __tablename__ = 'qa_run_checks'

    id = Column(Integer, primary_key=True)
    run_id = Column(Integer, ForeignKey('qa_runs.id', ondelete='CASCADE', name='fk_qa_run_checks_run'),
                    nullable=False, index=True)
    check = Column(String(24), nullable=False)
    passed = Column(Boolean, nullable=False)

    __table_args__ = (UniqueConstraint('run_id', 'check', name='uq_qa_run_checks_run_check'),)


class QaFinding(Base):
    __tablename__ = 'qa_findings'

    id = Column(Integer, primary_key=True)
    kind = Column(String(12), nullable=False)           # bug | ai_quality | ux
    title = Column(String(160), nullable=False)
    area = Column(String(20), nullable=False)
    severity = Column(String(2), nullable=False)        # s1 | s2 | s3 | s4
    rubric = Column(String(24), nullable=True)          # AI quality rubric check, see services/qa.py RUBRIC
    status = Column(String(10), nullable=False, default='new')
    steps = Column(Text, nullable=False)
    expected = Column(Text, nullable=False)
    actual = Column(Text, nullable=False)
    case_id = Column(Integer, ForeignKey('qa_test_cases.id', ondelete='SET NULL', name='fk_qa_findings_case'),
                     nullable=True, index=True)
    reported_by = Column(Integer, _user_fk('qa_findings', 'reported_by'), nullable=True)
    triaged_by = Column(Integer, _user_fk('qa_findings', 'triaged_by'), nullable=True)
    decision_note = Column(String(1000), nullable=True)  # the reason for a rejection, or the owner's note
    status_changed_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (Index('ix_qa_findings_status_severity', 'status', 'severity'),)


class QaFindingFile(Base):
    """A screenshot of test data attached to a finding (PNG or JPG)."""
    __tablename__ = 'qa_finding_files'

    id = Column(Integer, primary_key=True)
    finding_id = Column(Integer, ForeignKey('qa_findings.id', ondelete='CASCADE', name='fk_qa_finding_files_finding'),
                        nullable=False, index=True)
    filename = Column(String(200), nullable=False)
    content_type = Column(String(40), nullable=False)
    size_bytes = Column(Integer, nullable=False)
    sha256 = Column(String(64), nullable=False)
    storage_key = Column(String(300), nullable=True)
    content = Column(LargeBinary, nullable=True)
    uploaded_by = Column(Integer, _user_fk('qa_finding_files', 'uploaded_by'), nullable=True)
    uploaded_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class QaFindingEvent(Base):
    """Append-only history of a finding: reported, status moves, notes, screenshots."""
    __tablename__ = 'qa_finding_events'

    id = Column(Integer, primary_key=True)
    finding_id = Column(Integer, ForeignKey('qa_findings.id', ondelete='CASCADE', name='fk_qa_finding_events_finding'),
                        nullable=False, index=True)
    at = Column(DateTime, default=datetime.utcnow, nullable=False)
    user_id = Column(Integer, _user_fk('qa_finding_events', 'user'), nullable=True)
    action = Column(String(20), nullable=False)
    from_status = Column(String(10), nullable=True)
    to_status = Column(String(10), nullable=True)
    note = Column(String(1000), nullable=True)
