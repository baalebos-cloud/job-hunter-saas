"""Marketing M2: community development (Team console > Marketing > Community).

Communities (WhatsApp, Discord, Telegram, LinkedIn groups...), staff-entered
member counts, engagement activities, versioned community guidelines and the
relationship log. Member counts and attendance are typed in by staff and shown
as such; clicks and sign-ups from tracked links are counted (see services/marketing.py).
"""
from datetime import datetime

from sqlalchemy import Column, Date, DateTime, ForeignKey, Index, Integer, String, Text

from backend.app.database import Base


def _user_fk(table: str, column: str):
    return ForeignKey('users.id', ondelete='SET NULL', name=f'fk_{table}_{column}')


class Community(Base):
    __tablename__ = 'communities'

    id = Column(Integer, primary_key=True)
    code = Column(String(40), nullable=False, unique=True)      # tracked-link code, unique with campaign codes
    name = Column(String(160), nullable=False)
    platform = Column(String(20), nullable=False)               # whatsapp | discord | telegram | linkedin | facebook | slack | other
    join_url = Column(String(500), nullable=True)               # the community's own invite link (https)
    description = Column(String(1000), nullable=True)
    owner_id = Column(Integer, _user_fk('communities', 'owner'), nullable=True)
    status = Column(String(10), nullable=False, default='active')   # active | archived
    created_by = Column(Integer, _user_fk('communities', 'created_by'), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class CommunityMemberCount(Base):
    """A member count read off the platform by a staff member. History is kept."""
    __tablename__ = 'community_member_counts'

    id = Column(Integer, primary_key=True)
    community_id = Column(Integer, ForeignKey('communities.id', ondelete='CASCADE',
                                              name='fk_community_member_counts_community'), nullable=False, index=True)
    members = Column(Integer, nullable=False)
    as_of = Column(Date, nullable=False)
    entered_by = Column(Integer, _user_fk('community_member_counts', 'entered_by'), nullable=True)
    entered_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class CommunityActivity(Base):
    __tablename__ = 'community_activities'

    id = Column(Integer, primary_key=True)
    code = Column(String(40), nullable=False, unique=True)
    community_id = Column(Integer, ForeignKey('communities.id', ondelete='SET NULL',
                                              name='fk_community_activities_community'), nullable=True)
    kind = Column(String(16), nullable=False)          # webinar | ama | challenge | meetup | other
    title = Column(String(200), nullable=False)
    host = Column(String(120), nullable=True)          # as staff typed it
    starts_on = Column(Date, nullable=False)
    ends_on = Column(Date, nullable=True)
    status = Column(String(10), nullable=False, default='planned')   # planned | done | cancelled
    attendance = Column(Integer, nullable=True)        # entered by staff after the event
    created_by = Column(Integer, _user_fk('community_activities', 'created_by'), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (Index('ix_community_activities_starts_on', 'starts_on'),)


class CommunityGuideline(Base):
    """One row per version. At most one draft; approving it puts it in force."""
    __tablename__ = 'community_guidelines'

    id = Column(Integer, primary_key=True)
    version = Column(Integer, nullable=False, unique=True)
    body = Column(Text, nullable=False)
    change_note = Column(String(500), nullable=True)
    status = Column(String(12), nullable=False, default='draft')     # draft | in_force | superseded
    edited_by = Column(Integer, _user_fk('community_guidelines', 'edited_by'), nullable=True)
    approved_by = Column(Integer, _user_fk('community_guidelines', 'approved_by'), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class CommunityContact(Base):
    """Relationship log: moderators and key members (contains personal data, community:contacts only)."""
    __tablename__ = 'community_contacts'

    id = Column(Integer, primary_key=True)
    community_id = Column(Integer, ForeignKey('communities.id', ondelete='SET NULL',
                                              name='fk_community_contacts_community'), nullable=True)
    name = Column(String(120), nullable=False)
    relation = Column(String(16), nullable=False)       # moderator | key_member | creator | other
    notes = Column(String(2000), nullable=True)
    last_contacted_on = Column(Date, nullable=True)
    created_by = Column(Integer, _user_fk('community_contacts', 'created_by'), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
