"""Marketing M3: campus ambassador programme (Team console > Marketing > Ambassadors).

Applications come from a public page that stays closed until Legal signs off the
``ambassador_applications`` feature. An approved applicant is linked to their own
verified Baalebos account and gets an ambassador code. The code only attributes
sign-ups once the ambassador is active and has finished every required training
module. Progress counts verified, non-suspended accounts referred with that code
(the existing referral records, see models/referral.py). Rewards are recorded by
staff; nothing is paid automatically.
"""
from datetime import datetime

from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint

from backend.app.database import Base


def _user_fk(table: str, column: str):
    return ForeignKey('users.id', ondelete='SET NULL', name=f'fk_{table}_{column}')


class AmbassadorApplication(Base):
    """What an applicant typed on the public page. Personal data: managers only."""
    __tablename__ = 'ambassador_applications'

    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    email = Column(String(254), nullable=False, index=True)       # stored lower-case
    school = Column(String(160), nullable=False)
    country = Column(String(80), nullable=False)
    motivation = Column(Text, nullable=False)
    consent_at = Column(DateTime, nullable=False)                # ticked "I have read the privacy notice"
    status = Column(String(10), nullable=False, default='new')   # new | approved | declined
    review_note = Column(String(1000), nullable=True)            # staff only, never emailed
    reviewed_by = Column(Integer, _user_fk('ambassador_applications', 'reviewed_by'), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class Ambassador(Base):
    __tablename__ = 'ambassadors'

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE', name='fk_ambassadors_user'),
                     nullable=False, unique=True)
    application_id = Column(Integer, ForeignKey('ambassador_applications.id', ondelete='SET NULL',
                                                name='fk_ambassadors_application'), nullable=True)
    code = Column(String(24), nullable=False, unique=True)
    school = Column(String(160), nullable=True)
    country = Column(String(80), nullable=True)
    status = Column(String(10), nullable=False, default='active')   # active | paused | ended
    training_completed_at = Column(DateTime, nullable=True)         # set once every required module is done
    approved_by = Column(Integer, _user_fk('ambassadors', 'approved_by'), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class TrainingModule(Base):
    __tablename__ = 'ambassador_training_modules'

    id = Column(Integer, primary_key=True)
    title = Column(String(160), nullable=False)
    description = Column(String(1000), nullable=True)
    url = Column(String(500), nullable=True)                     # where the material lives (https)
    required = Column(Boolean, nullable=False, default=True)
    active = Column(Boolean, nullable=False, default=True)
    position = Column(Integer, nullable=False, default=0)
    created_by = Column(Integer, _user_fk('ambassador_training_modules', 'created_by'), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class TrainingCompletion(Base):
    """Recorded by staff (for example after a training call)."""
    __tablename__ = 'ambassador_training_completions'
    __table_args__ = (UniqueConstraint('ambassador_id', 'module_id', name='uq_ambassador_training_completion'),)

    id = Column(Integer, primary_key=True)
    ambassador_id = Column(Integer, ForeignKey('ambassadors.id', ondelete='CASCADE'), nullable=False, index=True)
    module_id = Column(Integer, ForeignKey('ambassador_training_modules.id', ondelete='CASCADE'), nullable=False)
    completed_on = Column(Date, nullable=False)
    recorded_by = Column(Integer, _user_fk('ambassador_training_completions', 'recorded_by'), nullable=True)
    recorded_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class AmbassadorTerm(Base):
    __tablename__ = 'ambassador_terms'

    id = Column(Integer, primary_key=True)
    name = Column(String(80), nullable=False)
    starts_on = Column(Date, nullable=False)
    ends_on = Column(Date, nullable=False)
    target_verified = Column(Integer, nullable=False)            # verified sign-ups each ambassador aims for
    created_by = Column(Integer, _user_fk('ambassador_terms', 'created_by'), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class RewardTier(Base):
    """A badge reached at a number of verified sign-ups in one term, and what it earns."""
    __tablename__ = 'ambassador_reward_tiers'

    id = Column(Integer, primary_key=True)
    name = Column(String(60), nullable=False)                    # the badge, e.g. "Bronze"
    min_verified = Column(Integer, nullable=False)
    reward = Column(String(300), nullable=False)                 # what is given, e.g. "Certificate and a Pro month"
    created_by = Column(Integer, _user_fk('ambassador_reward_tiers', 'created_by'), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class AmbassadorReward(Base):
    """A reward or recognition actually given. A record only: nothing is paid by the app."""
    __tablename__ = 'ambassador_rewards'
    __table_args__ = (Index('ix_ambassador_rewards_term', 'term_id', 'ambassador_id'),)

    id = Column(Integer, primary_key=True)
    ambassador_id = Column(Integer, ForeignKey('ambassadors.id', ondelete='CASCADE'), nullable=False)
    term_id = Column(Integer, ForeignKey('ambassador_terms.id', ondelete='SET NULL',
                                         name='fk_ambassador_rewards_term'), nullable=True)
    tier_id = Column(Integer, ForeignKey('ambassador_reward_tiers.id', ondelete='SET NULL',
                                         name='fk_ambassador_rewards_tier'), nullable=True)
    description = Column(String(300), nullable=False)
    issued_on = Column(Date, nullable=False)
    issued_by = Column(Integer, _user_fk('ambassador_rewards', 'issued_by'), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
