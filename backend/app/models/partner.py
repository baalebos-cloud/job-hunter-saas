"""Marketing M4: partnerships and collaborations (Team console > Marketing > Partnerships).

One pipeline for student organisations, influencers, promotional partners and
institutions. Moving a partner to "agreed" opens a partner-agreement matter in
Legal; a partner can only go live once that matter is closed and the Head of
Marketing confirms. Results come from the partner's tracked link and are counted,
never typed in. The contact person's details are personal data and are only
returned to partnership managers.
"""
from datetime import datetime

from sqlalchemy import Column, Date, DateTime, ForeignKey, Index, Integer, String, Text

from backend.app.database import Base


def _user_fk(table: str, column: str):
    return ForeignKey('users.id', ondelete='SET NULL', name=f'fk_{table}_{column}')


class Partner(Base):
    __tablename__ = 'partners'

    id = Column(Integer, primary_key=True)
    code = Column(String(40), nullable=False, unique=True)     # tracked-link code, shared namespace with campaigns
    name = Column(String(160), nullable=False)
    kind = Column(String(20), nullable=False)                  # student_org | influencer | promo_partner | institution | other
    stage = Column(String(12), nullable=False, default='prospect')  # prospect | contacted | in_talks | agreed | active | ended
    summary = Column(String(1000), nullable=True)              # what the partnership is about
    owner_id = Column(Integer, _user_fk('partners', 'owner'), nullable=True, index=True)
    next_follow_up = Column(Date, nullable=True)
    # The contact person (personal data, partnership managers only).
    contact_name = Column(String(120), nullable=True)
    contact_email = Column(String(254), nullable=True)
    contact_phone = Column(String(40), nullable=True)
    legal_matter_id = Column(Integer, ForeignKey('legal_matters.id', ondelete='SET NULL', name='fk_partners_legal_matter'),
                             nullable=True)
    campaign_id = Column(Integer, ForeignKey('marketing_campaigns.id', ondelete='SET NULL', name='fk_partners_campaign'),
                         nullable=True, index=True)
    activated_by = Column(Integer, _user_fk('partners', 'activated_by'), nullable=True)
    activated_at = Column(DateTime, nullable=True)
    ended_reason = Column(String(500), nullable=True)
    stage_changed_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    created_by = Column(Integer, _user_fk('partners', 'created_by'), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (Index('ix_partners_stage_follow_up', 'stage', 'next_follow_up'),)


class PartnerEvent(Base):
    """Append-only history: added, stage moves, notes, Legal handoff, activation."""
    __tablename__ = 'partner_events'

    id = Column(Integer, primary_key=True)
    partner_id = Column(Integer, ForeignKey('partners.id', ondelete='CASCADE', name='fk_partner_events_partner'),
                        nullable=False, index=True)
    at = Column(DateTime, default=datetime.utcnow, nullable=False)
    user_id = Column(Integer, _user_fk('partner_events', 'user'), nullable=True)
    action = Column(String(20), nullable=False)
    note = Column(Text, nullable=True)
