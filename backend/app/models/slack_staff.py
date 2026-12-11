"""Slack for staff (Owner console > Access control > Slack).

- ``SlackSettings``: one row holding the workspace invite link that staff
  invitation emails carry. Slack only lets Enterprise Grid apps invite people
  by email, so new staff join through this link.
- ``SlackChannel``: which Slack channel each staff department uses.
- ``SlackMembership``: where each staff member stands: waiting to join Slack,
  added to their department channel, removed, or a problem to fix.
No Slack messages are stored; only ids, the channel name and a status.
"""
from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, UniqueConstraint

from backend.app.database import Base


class SlackSettings(Base):
    __tablename__ = 'slack_settings'

    id = Column(Integer, primary_key=True)
    invite_link = Column(String(300), nullable=True)
    updated_by = Column(Integer, ForeignKey('users.id', ondelete='SET NULL', name='fk_slack_settings_user'),
                        nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class SlackChannel(Base):
    __tablename__ = 'slack_channels'

    department = Column(String(30), primary_key=True)      # services/departments.py DEPARTMENTS key
    channel_id = Column(String(20), nullable=False)
    channel_name = Column(String(80), nullable=False)
    is_private = Column(Integer, nullable=False, default=0)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class SlackMembership(Base):
    __tablename__ = 'slack_memberships'

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE', name='fk_slack_memberships_user'),
                     nullable=False)
    slack_user_id = Column(String(20), nullable=True)
    department = Column(String(30), nullable=True)
    channel_id = Column(String(20), nullable=True)
    # waiting (not in Slack yet) | added | removed | no_channel | error
    status = Column(String(12), nullable=False, default='waiting')
    detail = Column(String(200), nullable=True)            # Slack's error code when status is "error"
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (UniqueConstraint('user_id', name='uq_slack_memberships_user'),)
