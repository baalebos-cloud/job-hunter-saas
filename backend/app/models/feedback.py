"""Marketing M5: user feedback. An optional 1-5 rating with a short comment, at most
once per calendar month per account. Reported to staff as totals and anonymous
comments only (no names, emails or dates finer than the month)."""
from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, UniqueConstraint

from backend.app.database import Base


class UserFeedback(Base):
    __tablename__ = 'user_feedback'
    __table_args__ = (UniqueConstraint('user_id', 'month', name='uq_user_feedback_user_month'),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE', name='fk_user_feedback_user'),
                     nullable=False, index=True)
    month = Column(String(7), nullable=False, index=True)       # YYYY-MM
    rating = Column(Integer, nullable=False)                     # 1-5
    comment = Column(String(1000), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
