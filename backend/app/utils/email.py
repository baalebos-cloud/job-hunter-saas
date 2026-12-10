# =============================================================================
# backend/app/utils/email.py
# Every message goes through Resend's HTTPS API when RESEND_API_KEY is set.
# Railway blocks outbound SMTP, so SMTP is only a fallback for local setups.
# =============================================================================
import base64
import logging
import httpx
import smtplib
import ssl
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from backend.app.core.config import settings


def brand_logo_html(reverse: bool = False, height: int = 32, center: bool = False) -> str:
    """The Baalebos logo for email headers, as a hosted PNG (SVG is not shown by Gmail or Outlook).

    Served by the API (``/brand/...`` in main.py): the website sits behind a browser
    check that mail providers' image fetchers can't pass. Falls back to the website's
    copy when API_PUBLIC_URL is not set."""
    name = "logo-email-reverse.png" if reverse else "logo-email.png"
    base = (settings.API_PUBLIC_URL or settings.FRONTEND_URL).rstrip('/')
    src = f"{base}/brand/{name}"
    width = round(height * 5.63)
    margin = "0 auto" if center else "0"
    return (f'<img src="{src}" width="{width}" height="{height}" alt="Baalebos" '
            f'style="display:block;border:0;outline:none;margin:{margin};height:{height}px;width:{width}px;">')

logger = logging.getLogger(__name__)


def _send(to_email: str, subject: str, html_content: str, reply_to: str | None = None,
          attachments: list[dict] | None = None) -> bool:
    """Deliver one email. Resend (HTTPS) when configured, else SMTP over SSL.

    Every flow (password reset, welcome, notifications) uses this, so no
    message silently depends on SMTP on a host that blocks it."""
    extra = {"reply_to": reply_to} if reply_to else {}
    if attachments:
        extra["attachments"] = attachments
    if settings.RESEND_API_KEY:
        return _send_resend_verification(to_email, subject, html_content, **extra)
    if not settings.SMTP_HOST:
        logger.warning("email_delivery_failed provider=none reason=not_configured")
        return False
    return _send_smtp(to_email, subject, html_content, **extra)


def _send_smtp(to_email: str, subject: str, html_content: str, reply_to: str | None = None,
               attachments: list[dict] | None = None) -> bool:
    """SMTP over SSL (local development and hosts that allow outbound SMTP)."""
    msg = MIMEMultipart("mixed" if attachments else "alternative")
    msg["Subject"] = subject
    msg["From"]    = f"{settings.EMAILS_FROM_NAME} <{settings.EMAILS_FROM_EMAIL}>"
    msg["To"]      = to_email
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.attach(MIMEText(html_content, "html"))
    for item in attachments or []:
        maintype, _, subtype = item.get("content_type", "application/octet-stream").partition("/")
        part = MIMEBase(maintype, subtype)
        part.set_payload(item["content"])
        encoders.encode_base64(part)
        part.add_header("Content-Disposition", "attachment", filename=item["filename"])
        msg.attach(part)

    try:
        with smtplib.SMTP_SSL(settings.SMTP_HOST, int(settings.SMTP_PORT)) as server:
            server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.sendmail(settings.EMAILS_FROM_EMAIL, to_email, msg.as_string())
        logger.info("email_delivery_accepted provider=smtp")
        return True
    except Exception as exc:
        # No recipient or exception text: both can carry PII or credentials.
        logger.warning("email_delivery_failed provider=smtp error_type=%s", type(exc).__name__)
        return False


def _send_resend_verification(to_email: str, subject: str, html_content: str, reply_to: str | None = None,
                              attachments: list[dict] | None = None) -> bool:
    # HTTPS works on Railway Hobby. Do not fall back to SMTP on API
    # failure: a timed-out send may already have been accepted.
    payload = {"from": f"{settings.EMAILS_FROM_NAME} <{settings.EMAILS_FROM_EMAIL}>",
               "to": [to_email], "subject": subject, "html": html_content}
    if reply_to:
        payload["reply_to"] = [reply_to]
    if attachments:
        payload["attachments"] = [{"filename": a["filename"], "content": base64.b64encode(a["content"]).decode(),
                                   **({"content_type": a["content_type"]} if a.get("content_type") else {})}
                                  for a in attachments]
    try:
        response = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {settings.RESEND_API_KEY}"},
            json=payload,
            timeout=15.0,
        )
        if not 200 <= response.status_code < 300:
            logger.warning("email_delivery_failed provider=resend status=%s", response.status_code)
            return False
        body = response.json()
        if not isinstance(body, dict) or not isinstance(body.get("id"), str) or not body["id"]:
            logger.warning("email_delivery_failed provider=resend reason=invalid_acknowledgement")
            return False
        logger.info("email_delivery_accepted provider=resend")
        return True
    except Exception as exc:
        # Provider bodies and exception strings can expose tokens or PII.
        logger.warning("email_delivery_failed provider=resend error_type=%s", type(exc).__name__)
        return False



def send_resend_message(to_email: str, subject: str, html_content: str, text_content: str = "",
                        headers: dict | None = None, idempotency_key: str | None = None) -> tuple[bool, str | None]:
    """Resend send with a plain-text part, custom headers (e.g. List-Unsubscribe)
    and an idempotency key, so a retried send can never deliver twice.
    Returns (accepted, reason); never logs addresses or provider bodies."""
    if not settings.RESEND_API_KEY:
        return False, "not_configured"
    payload = {"from": f"{settings.EMAILS_FROM_NAME} <{settings.EMAILS_FROM_EMAIL}>",
               "to": [to_email], "subject": subject, "html": html_content}
    if text_content:
        payload["text"] = text_content
    if headers:
        payload["headers"] = headers
    request_headers = {"Authorization": f"Bearer {settings.RESEND_API_KEY}"}
    if idempotency_key:
        request_headers["Idempotency-Key"] = idempotency_key[:256]
    try:
        response = httpx.post("https://api.resend.com/emails", headers=request_headers, json=payload, timeout=15.0)
        if not 200 <= response.status_code < 300:
            return False, f"http_{response.status_code}"
        body = response.json()
        if not isinstance(body, dict) or not isinstance(body.get("id"), str) or not body["id"]:
            return False, "invalid_acknowledgement"
        return True, None
    except Exception as exc:
        return False, type(exc).__name__


def send_verification_email(to_email: str, token: str, full_name: str = "") -> bool:
    """
    Sends email verification link after signup.
    Link: settings.FRONTEND_URL/verify-email?token=<token>
    Backend handles: GET /api/v1/auth/verify-email?token=<token>
    """
    verification_link = f"{settings.FRONTEND_URL}/verify-email?token={token}"
    name    = full_name or to_email.split("@")[0]
    subject = "Confirm your email address — Baalebos Cloud"

    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head><meta charset="utf-8"></head>
    <body style="font-family:'Inter',Arial,sans-serif;background-color:#f8fafc;padding:40px 20px;">
      <div style="max-width:600px;margin:0 auto;">

        <!-- Header -->
        <div style="background:#0f172a;border-radius:16px;padding:32px;text-align:center;margin-bottom:24px;">
          {brand_logo_html(reverse=True, height=32, center=True)}
          <p style="color:#94a3b8;font-size:11px;margin:12px 0 0;letter-spacing:2px;text-transform:uppercase;">AI Talent Infrastructure</p>
        </div>

        <!-- Body -->
        <div style="background:#ffffff;border-radius:16px;padding:32px;border:1px solid #e2e8f0;">
          <h2 style="color:#0f172a;font-size:20px;font-weight:800;margin:0 0 12px;">Confirm your email ✅</h2>
          <p style="color:#475569;font-size:15px;line-height:1.6;margin:0 0 24px;">
            Hi <strong>{name}</strong>, welcome to Baalebos Cloud!<br/>
            Click the button below to verify your email address and activate your account.
          </p>

          <!-- CTA -->
          <div style="text-align:center;margin:32px 0;">
            <a href="{verification_link}"
              style="display:inline-block;background:#10b981;color:#ffffff;font-weight:800;
                     font-size:14px;padding:16px 36px;border-radius:12px;text-decoration:none;
                     letter-spacing:1px;text-transform:uppercase;">
              Verify My Email →
            </a>
          </div>

          <p style="color:#94a3b8;font-size:12px;text-align:center;margin:0 0 20px;">
            This link expires in <strong>24 hours</strong>.<br/>
            If you didn't create an account, you can safely ignore this email.
          </p>

          <!-- Fallback link -->
          <div style="background:#f8fafc;border-radius:12px;padding:16px;border:1px solid #e2e8f0;">
            <p style="color:#64748b;font-size:11px;margin:0 0 6px;font-weight:700;">
              If the button doesn't work, copy this link into your browser:
            </p>
            <a href="{verification_link}"
              style="color:#10b981;font-size:11px;word-break:break-all;">
              {verification_link}
            </a>
          </div>
        </div>

        <p style="text-align:center;color:#cbd5e1;font-size:11px;margin-top:24px;">
          © {datetime.now().year} Baalebos Cloud · Built for global engineers
        </p>
      </div>
    </body>
    </html>
    """
    return send_account_message(to_email, subject, html_content)


def send_account_message(to_email: str, subject: str, html_content: str, reply_to: str | None = None,
                         attachments: list[dict] | None = None) -> bool:
    """Account-access messages (verification, employer approval). Same transport as every other email.
    ``attachments``: [{filename, content (bytes), content_type}], e.g. a calendar invite."""
    return _send(to_email, subject, html_content, reply_to=reply_to, attachments=attachments)


def send_welcome_email(to_email: str, full_name: str = "") -> bool:
    """
    Sent after successful email verification.
    Gives the user onboarding steps and a CTA to the dashboard.
    """
    name    = full_name or to_email.split("@")[0]
    subject = "You're verified: welcome to Baalebos"

    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head><meta charset="utf-8"></head>
    <body style="font-family:'Inter',Arial,sans-serif;background-color:#f8fafc;padding:40px 20px;">
      <div style="max-width:600px;margin:0 auto;">

        <div style="background:#0f172a;border-radius:16px;padding:32px;text-align:center;margin-bottom:24px;">
          {brand_logo_html(reverse=True, height=32, center=True)}
          <p style="color:#94a3b8;font-size:11px;margin:12px 0 0;letter-spacing:2px;text-transform:uppercase;">AI Talent Infrastructure</p>
        </div>

        <div style="background:#ffffff;border-radius:16px;padding:32px;border:1px solid #e2e8f0;">
          <h2 style="color:#0f172a;font-size:20px;font-weight:800;margin:0 0 12px;">You're verified</h2>
          <p style="color:#475569;font-size:15px;line-height:1.6;margin:0 0 24px;">
            Hi <strong>{name}</strong>, your account is now fully active.
            Here's how to get started:
          </p>

          <!-- Steps -->
          {''.join([_step(n, t, d) for n, t, d in [
              ('1', 'Upload your resume',        'Get an instant ATS score and AI-optimized PDF'),
              ('2', 'Browse live tech jobs',     'Filtered by your country and career track'),
              ('3', 'Track your applications',   'See ATS match scores for every role you apply to'),
              ('4', 'Refer friends',             'Invite friends from the Referrals page'),
          ]])}

          <div style="text-align:center;margin-top:32px;">
            <a href="{settings.FRONTEND_URL}"
              style="display:inline-block;background:#10b981;color:#ffffff;font-weight:800;
                     font-size:13px;padding:14px 28px;border-radius:12px;text-decoration:none;
                     letter-spacing:1px;text-transform:uppercase;">
              Go to My Dashboard →
            </a>
          </div>
        </div>

        <p style="text-align:center;color:#cbd5e1;font-size:11px;margin-top:24px;">
          © {datetime.now().year} Baalebos Cloud · Built for global engineers
        </p>
      </div>
    </body>
    </html>
    """
    return _send(to_email, subject, html_content)


def send_password_reset_email(to_email: str, token: str, full_name: str = "", hours: int = 1) -> bool:
    """Password reset link: settings.FRONTEND_URL/reset-password?token=<token>, valid for ``hours``."""
    from html import escape
    reset_url = f"{settings.FRONTEND_URL.rstrip('/')}/reset-password?token={token}"
    name = escape((full_name or to_email.split("@")[0]).split()[0])
    expiry = "1 hour" if hours == 1 else f"{hours} hours"
    subject = "Reset your Baalebos password"
    html_content = f"""<!DOCTYPE html><html><head><meta charset="utf-8"></head>
<body style="font-family:Inter,Arial,sans-serif;background:#f8fafc;padding:32px 16px;margin:0;">
  <div style="max-width:560px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;border-radius:16px;padding:32px;">
    <div style="margin-bottom:20px;">{brand_logo_html()}</div>
    <h1 style="font-size:20px;color:#0f172a;margin:0 0 12px;">Reset your password</h1>
    <p style="color:#475569;font-size:15px;line-height:1.6;margin:0 0 24px;">Hi {name}, we received a request to reset the password for your Baalebos account. This link works once and expires in {expiry}.</p>
    <p style="margin:0 0 24px;"><a href="{reset_url}" style="display:inline-block;background:#047857;color:#ffffff;font-weight:600;font-size:15px;padding:12px 22px;border-radius:10px;text-decoration:none;">Choose a new password</a></p>
    <p style="color:#64748b;font-size:13px;line-height:1.6;margin:0 0 8px;">If the button doesn't work, copy this link into your browser:</p>
    <p style="font-size:12px;word-break:break-all;margin:0 0 24px;"><a href="{reset_url}" style="color:#047857;">{reset_url}</a></p>
    <p style="color:#94a3b8;font-size:12px;line-height:1.6;margin:0;border-top:1px solid #f1f5f9;padding-top:16px;">If you didn't ask for this, you can ignore this email: your password stays the same. Questions? {settings.SUPPORT_EMAIL}</p>
  </div>
</body></html>"""
    return _send(to_email, subject, html_content)


def _step(num: str, title: str, desc: str) -> str:
    """Reusable onboarding step block for welcome email."""
    return f"""
    <div style="display:flex;gap:12px;margin-bottom:16px;align-items:flex-start;">
      <div style="width:28px;height:28px;background:#10b981;border-radius:50%;
                  display:flex;align-items:center;justify-content:center;
                  color:white;font-weight:800;font-size:12px;flex-shrink:0;">{num}</div>
      <div>
        <p style="margin:0;color:#0f172a;font-size:14px;font-weight:700;">{title}</p>
        <p style="margin:2px 0 0;color:#64748b;font-size:13px;">{desc}</p>
      </div>
    </div>
    """
