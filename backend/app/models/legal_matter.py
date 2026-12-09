"""Legal matters (Team console > Legal matters).

Contract reviews, partner agreements, takedowns, disputes and other work for
the Legal department. Notes and history are append-only. Files are stored the
same way resumes are (private S3 with KMS when configured, else in the row)
and every upload and download is recorded.
"""
from datetime import datetime

from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Index, Integer, LargeBinary, String, Text

from backend.app.database import Base


def _user_fk(table: str, column: str):
    return ForeignKey('users.id', ondelete='SET NULL', name=f'fk_{table}_{column}')


class LegalMatter(Base):
    __tablename__ = 'legal_matters'

    id = Column(Integer, primary_key=True)
    kind = Column(String(24), nullable=False)          # contract_review | partner_agreement | takedown | dispute | other
    title = Column(String(200), nullable=False)
    counterparty = Column(String(200), nullable=True)  # the other side, as staff typed it
    priority = Column(String(10), nullable=False, default='normal')   # low | normal | high | urgent
    status = Column(String(20), nullable=False, default='open')       # open | in_progress | waiting | closed
    assignee_id = Column(Integer, _user_fk('legal_matters', 'assignee'), nullable=True, index=True)
    due_on = Column(Date, nullable=True)
    legal_hold = Column(Boolean, nullable=False, default=False)
    outcome_note = Column(String(2000), nullable=True)
    closed_at = Column(DateTime, nullable=True)
    created_by = Column(Integer, _user_fk('legal_matters', 'created_by'), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (Index('ix_legal_matters_status_due', 'status', 'due_on'),)


class LegalMatterFile(Base):
    __tablename__ = 'legal_matter_files'

    id = Column(Integer, primary_key=True)
    matter_id = Column(Integer, ForeignKey('legal_matters.id', ondelete='CASCADE', name='fk_legal_matter_files_matter'),
                       nullable=False, index=True)
    filename = Column(String(200), nullable=False)
    content_type = Column(String(100), nullable=False)
    size_bytes = Column(Integer, nullable=False)
    sha256 = Column(String(64), nullable=False)
    storage_key = Column(String(300), nullable=True)
    content = Column(LargeBinary, nullable=True)
    uploaded_by = Column(Integer, _user_fk('legal_matter_files', 'uploaded_by'), nullable=True)
    uploaded_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    download_count = Column(Integer, nullable=False, default=0)


class LegalMatterEvent(Base):
    """Append-only history: opened, updates, notes, files, hold, closed."""
    __tablename__ = 'legal_matter_events'

    id = Column(Integer, primary_key=True)
    matter_id = Column(Integer, ForeignKey('legal_matters.id', ondelete='CASCADE', name='fk_legal_matter_events_matter'),
                       nullable=False, index=True)
    at = Column(DateTime, default=datetime.utcnow, nullable=False)
    user_id = Column(Integer, _user_fk('legal_matter_events', 'user'), nullable=True)
    action = Column(String(30), nullable=False)
    note = Column(Text, nullable=True)
