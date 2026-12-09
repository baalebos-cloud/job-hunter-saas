"""Initialize isolated test settings before any module imports Settings."""
import os

os.environ['DATABASE_URL'] = 'sqlite://'
os.environ['SECRET_KEY'] = 'test-key-only-not-for-production'
os.environ['ENVIRONMENT'] = 'test'
os.environ.setdefault('ADMIN_2FA_REQUIRED', 'false')   # enforced in test_admin_console.py

import pytest


@pytest.fixture(autouse=True)
def _isolate_audit_buffer():
    """Start every test with an empty audit buffer so request rows queued by an
    earlier test are never written into this test's database."""
    from backend.app.services import audit
    audit.discard_pending()
    yield
