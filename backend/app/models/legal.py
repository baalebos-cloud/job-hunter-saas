"""Legal documents (Terms, Privacy, Cookies, Refunds, Acceptable Use, Employer Terms,
AI Use Notice, Data Processing Addendum).

Each document has at most one working copy, which moves Draft -> In review ->
Approved -> Published. Publishing gives it the next version number and archives
the version it replaces, so every published text is kept for the record. Until a
version is published the site shows the bundled starter text, marked as a draft
pending legal review; documents without starter text stay hidden until published."""
from datetime import datetime

from sqlalchemy import (Boolean, Column, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint,
                        text)

from backend.app.database import Base

WORKING = ('draft', 'in_review', 'approved')


class LegalDocumentVersion(Base):
    __tablename__ = "legal_document_versions"
    __table_args__ = (Index("ix_legal_versions_slug_status", "slug", "status"),)

    id = Column(Integer, primary_key=True)
    slug = Column(String(40), nullable=False)
    version = Column(Integer, nullable=True)            # set when published
    status = Column(String(12), nullable=False)          # draft | in_review | approved | published | archived
    title = Column(String(120), nullable=False)
    body = Column(Text, nullable=False)
    note = Column(String(255), nullable=True)            # what changed, shown in the history
    edited_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    published_at = Column(DateTime, nullable=True)
    # Review workflow
    submitted_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    submitted_at = Column(DateTime, nullable=True)
    approved_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    review_note = Column(String(500), nullable=True)     # why a reviewer sent it back
    published_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    scheduled_for = Column(DateTime, nullable=True)      # approved and waiting to go live
    effective_at = Column(DateTime, nullable=True)       # when the version takes effect
    # Material change: members see a banner and get one email
    material = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    notice_sent_through = Column(Integer, nullable=False, default=0, server_default="0")   # last user id emailed
    notice_done_at = Column(DateTime, nullable=True)


class LegalNoticeDismissal(Base):
    """A member closed the "we updated our ..." banner for one published version."""
    __tablename__ = "legal_notice_dismissals"
    __table_args__ = (UniqueConstraint("user_id", "version_id", name="uq_legal_notice_dismissal"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    version_id = Column(Integer, ForeignKey("legal_document_versions.id", ondelete="CASCADE"), nullable=False)
    dismissed_at = Column(DateTime, default=datetime.utcnow, nullable=False)
