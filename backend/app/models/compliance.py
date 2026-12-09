"""Compliance register and feature sign-offs (Legal console, see services/compliance.py).

The register lists legal obligations (a law or rule, who owns it, its status and
when it must next be reviewed). Every change is kept in ``compliance_changes``.

Some features need a legal sign-off before any company can turn them on. Each
decision is a row in ``feature_signoffs``; the newest row for a feature is its
current state, and no row means it is still waiting for review.
"""
from datetime import datetime

from sqlalchemy import JSON, Column, Date, DateTime, ForeignKey, Index, Integer, String, Text

from backend.app.database import Base


class ComplianceItem(Base):
    __tablename__ = 'compliance_items'

    id = Column(Integer, primary_key=True)
    title = Column(String(200), nullable=False)
    source = Column(String(300), nullable=True)              # the law or rule, e.g. "Regulation (EU) 2024/1689"
    owner_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL', name='fk_compliance_items_owner'),
                      nullable=True, index=True)
    status = Column(String(16), nullable=False, default='not_assessed')  # not_assessed | in_progress | at_risk | compliant
    review_date = Column(Date, nullable=True)
    features = Column(JSON, nullable=False, default=list)    # keys from services.compliance.FEATURES
    notes = Column(Text, nullable=True)
    evidence = Column(JSON, nullable=False, default=list)    # [{"label": str, "url": str}]
    # The review date each reminder was last sent for, so a moved date gets fresh reminders.
    reminded_14_for = Column(Date, nullable=True)
    reminded_3_for = Column(Date, nullable=True)
    created_by = Column(Integer, ForeignKey('users.id', ondelete='SET NULL', name='fk_compliance_items_created_by'),
                        nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class ComplianceChange(Base):
    __tablename__ = 'compliance_changes'

    id = Column(Integer, primary_key=True)
    item_id = Column(Integer, ForeignKey('compliance_items.id', ondelete='CASCADE'), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL', name='fk_compliance_changes_user'),
                     nullable=True)
    at = Column(DateTime, default=datetime.utcnow, nullable=False)
    changes = Column(JSON, nullable=False)                   # {"field": [old, new]}; {"created": true} on creation


class FeatureSignoff(Base):
    __tablename__ = 'feature_signoffs'
    __table_args__ = (Index('ix_feature_signoffs_feature', 'feature', 'id'),)

    id = Column(Integer, primary_key=True)
    feature = Column(String(40), nullable=False)
    decision = Column(String(12), nullable=False)            # approved | rejected | withdrawn
    note = Column(String(1000), nullable=True)
    item_ids = Column(JSON, nullable=False, default=list)    # register entries the reviewer checked
    decided_by = Column(Integer, ForeignKey('users.id', ondelete='SET NULL', name='fk_feature_signoffs_user'),
                        nullable=True)
    decided_at = Column(DateTime, default=datetime.utcnow, nullable=False)
