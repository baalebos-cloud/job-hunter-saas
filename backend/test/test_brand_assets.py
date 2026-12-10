"""The email logo is served by the API, and every email template points at it."""
import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import settings
from backend.app.main import app
from backend.app.utils import email


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr('backend.app.core.rate_limit.hit', lambda key, limit, window: (True, 0))
    return TestClient(app)


def test_logos_are_public_pngs(client):
    for name in ("logo-email.png", "logo-email-reverse.png"):
        r = client.get(f"/brand/{name}")
        assert r.status_code == 200
        assert r.headers["content-type"] == "image/png"
        assert r.content[:8] == b"\x89PNG\r\n\x1a\n"
        assert "max-age" in r.headers.get("cache-control", "")


def test_only_the_two_logos_are_served(client):
    for name in ("favicon.ico", "..%2Fmain.py", "logo-email.svg", "README.md"):
        assert client.get(f"/brand/{name}").status_code == 404


def test_emails_use_the_api_address(monkeypatch):
    monkeypatch.setattr(settings, "API_PUBLIC_URL", "https://api.example.test")
    assert 'src="https://api.example.test/brand/logo-email.png"' in email.brand_logo_html()
    assert "logo-email-reverse.png" in email.brand_logo_html(reverse=True)
    sent = {}
    monkeypatch.setattr(email, "_send", lambda to, subject, html, *a, **k: sent.update(html=html) or True)
    email.send_password_reset_email("someone@example.com", "tok", "Sam")
    assert "https://api.example.test/brand/logo-email.png" in sent["html"]


def test_falls_back_to_the_website(monkeypatch):
    monkeypatch.setattr(settings, "API_PUBLIC_URL", "")
    assert f'{settings.FRONTEND_URL.rstrip("/")}/brand/logo-email.png' in email.brand_logo_html()
