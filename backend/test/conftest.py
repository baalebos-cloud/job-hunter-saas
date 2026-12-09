"""Initialize isolated test settings before any module imports Settings."""
import os

os.environ['DATABASE_URL'] = 'sqlite://'
os.environ['SECRET_KEY'] = 'test-key-only-not-for-production'
os.environ['ENVIRONMENT'] = 'test'
os.environ.setdefault('ADMIN_2FA_REQUIRED', 'false')   # enforced in test_admin_console.py

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _drain_audit_queue():
    """Write any audit rows queued by the previous test before this one starts.

    The audit writer is a background thread shared by every test. Without this,
    rows from an earlier test could land in the next test's database.
    """
    from backend.app.services import audit
    audit.flush()
    yield
