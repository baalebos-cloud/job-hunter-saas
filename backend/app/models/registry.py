"""Import every model module so Base.metadata is complete (Alembic, scripts)."""


def import_all_models():
    from backend.app.models import (ai_interview, api_key, application, automation, branding, company, complimentary, compliance, qa, slack_staff, privacy_request, legal_matter, marketing, community, ambassador, partner, feedback, growth, contract_hub, interview, job, legal, offer, referral, resume,  # noqa: F401
                                    security, security_event, studio, subscription, support, team, user)
    try:
        from backend.app.models import audit  # noqa: F401
    except ImportError:
        pass
    from backend.app.database import Base
    return Base.metadata
