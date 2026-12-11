"""Complimentary plans granted by the owner (Owner console > Users).

A grant gives one account Pro or Enterprise until ``expires_at`` without any
payment. It never touches the account's Stripe subscription: when it ends or is
revoked, the account is back on whatever it pays for. A complimentary
Enterprise plan does not make the account a team owner.
"""
from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String

from backend.app.database import Base


class ComplimentaryPlan(Base):
    __tablename__ = 'complimentary_plans'

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE', name='fk_complimentary_plans_user'),
                     nullable=False)
    plan = Column(String(12), nullable=False)            # pro | enterprise
    reason = Column(String(300), nullable=False)
    starts_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    granted_by = Column(Integer, ForeignKey('users.id', ondelete='SET NULL', name='fk_complimentary_plans_granted_by'),
                        nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    revoked_by = Column(Integer, ForeignKey('users.id', ondelete='SET NULL', name='fk_complimentary_plans_revoked_by'),
                        nullable=True)

    __table_args__ = (Index('ix_complimentary_plans_user_active', 'user_id', 'revoked_at', 'expires_at'),)
