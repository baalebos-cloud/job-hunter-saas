"""Contract & hourly work hub: a list of outside platforms where members can find
remote contract or hourly work. We link out; we never copy their listings.

Nothing here is invented. A platform reaches members only when an admin has
marked it verified (with a note on where the facts were checked) and set it live,
and only while the hub itself is switched on. Drafts and unverified entries are
seen by admins only.
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String

from backend.app.database import Base

PAY_TYPES = ('hourly', 'per_project', 'contract', 'varies')
STATUSES = ('draft', 'live')
HUB_FLAG = 'contract_hub_visible'


class ContractPlatform(Base):
    __tablename__ = 'contract_platforms'

    id = Column(Integer, primary_key=True)
    slug = Column(String(40), nullable=False, unique=True, index=True)
    name = Column(String(80), nullable=False)
    label = Column(String(40), nullable=False, default='Partner opportunity')
    headline = Column(String(160), nullable=False)
    description = Column(String(1000), nullable=False)
    facts = Column(JSON, nullable=False, default=list)                  # up to 4 short facts
    pay_type = Column(String(20), nullable=False, default='hourly')
    url = Column(String(500), nullable=False)
    is_referral = Column(Boolean, nullable=False, default=False)
    disclaimer = Column(String(300), nullable=True)
    status = Column(String(10), nullable=False, default='draft', index=True)
    verified = Column(Boolean, nullable=False, default=False)
    verification_note = Column(String(500), nullable=True)              # where the facts were checked
    verified_by_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL', name='fk_contract_platform_verifier'),
                            nullable=True)
    verified_at = Column(DateTime, nullable=True)
    sort_order = Column(Integer, nullable=False, default=100)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class SiteFlag(Base):
    """On/off switches staff can flip without a deploy. Off unless a row says on."""
    __tablename__ = 'site_flags'

    key = Column(String(60), primary_key=True)
    enabled = Column(Boolean, nullable=False, default=False)
    updated_by_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL', name='fk_site_flag_updater'),
                           nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
