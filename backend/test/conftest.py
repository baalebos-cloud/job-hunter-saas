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


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_teardown(item, nextitem):
    """Finish queued audit writes before any fixture is torn down.

    Test fixtures share one in-memory SQLite connection (StaticPool) and close it
    with engine.dispose() at teardown. The audit writer thread writes to that same
    connection, so closing it mid-write crashes the interpreter (segfault in
    sqlite). Draining here, ahead of fixture teardown, makes every fixture safe
    without each test file having to remember audit.flush().
    """
    from backend.app.services import audit
    audit.flush()
