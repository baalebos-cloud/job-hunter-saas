"""Marketing (Team console > Marketing > Campaigns).

Campaigns, the content calendar and the feature promotion list. Results are
never typed in: clicks come from the campaign's tracked link
(growth_counters ``campaign_click:<code>``) and sign-ups from the UTM tags the
sign-up form already stores (users.signup_utm_campaign).
"""
from datetime import datetime

from sqlalchemy import Column, Date, DateTime, ForeignKey, Index, Integer, String

from backend.app.database import Base


def _user_fk(table: str, column: str):
    return ForeignKey('users.id', ondelete='SET NULL', name=f'fk_{table}_{column}')


class MarketingCampaign(Base):
    __tablename__ = 'marketing_campaigns'

    id = Column(Integer, primary_key=True)
    code = Column(String(40), nullable=False, unique=True)        # utm_campaign value, lower case
    name = Column(String(200), nullable=False)
    goal = Column(String(1000), nullable=True)
    channels = Column(String(200), nullable=False, default='')    # comma-separated CHANNELS keys
    starts_on = Column(Date, nullable=True)
    ends_on = Column(Date, nullable=True)
    owner_id = Column(Integer, _user_fk('marketing_campaigns', 'owner'), nullable=True)
    status = Column(String(16), nullable=False, default='draft')  # draft | approved | cancelled
    review_note = Column(String(1000), nullable=True)
    approved_by = Column(Integer, _user_fk('marketing_campaigns', 'approved_by'), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    created_by = Column(Integer, _user_fk('marketing_campaigns', 'created_by'), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class MarketingPost(Base):
    __tablename__ = 'marketing_posts'

    id = Column(Integer, primary_key=True)
    day = Column(Date, nullable=False)
    channel = Column(String(20), nullable=False)
    text = Column(String(2000), nullable=False)
    campaign_id = Column(Integer, ForeignKey('marketing_campaigns.id', ondelete='SET NULL',
                                             name='fk_marketing_posts_campaign'), nullable=True)
    status = Column(String(10), nullable=False, default='planned')  # planned | posted | skipped
    post_url = Column(String(500), nullable=True)
    created_by = Column(Integer, _user_fk('marketing_posts', 'created_by'), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (Index('ix_marketing_posts_day', 'day'),)


class MarketingFeature(Base):
    __tablename__ = 'marketing_features'

    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    wording = Column(String(2000), nullable=False)
    status = Column(String(10), nullable=False, default='draft')    # draft | approved
    approved_by = Column(Integer, _user_fk('marketing_features', 'approved_by'), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    last_promoted_on = Column(Date, nullable=True)
    created_by = Column(Integer, _user_fk('marketing_features', 'created_by'), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
