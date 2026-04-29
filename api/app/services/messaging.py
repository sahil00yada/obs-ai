"""Email and SMS delivery for OTPs and invitations."""
import logging
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import asyncio
from functools import partial
from typing import Optional

from app.config import settings

logger = logging.getLogger(__name__)


def _send_email_sync(to: str, subject: str, html: str) -> None:
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = settings.smtp_from
    msg["To"] = to
    msg.attach(MIMEText(html, "html"))

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as smtp:
        smtp.ehlo()
        smtp.starttls()
        smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.sendmail(settings.smtp_from, to, msg.as_string())


async def send_email(to: str, subject: str, html: str) -> bool:
    if not settings.smtp_host or not settings.smtp_user:
        logger.warning("SMTP not configured — skipping email to %s", to)
        return False
    loop = asyncio.get_event_loop()
    try:
        await loop.run_in_executor(None, partial(_send_email_sync, to, subject, html))
        logger.info("Email sent to %s: %s", to, subject)
        return True
    except Exception as exc:
        logger.error("Email delivery failed to %s: %s", to, exc)
        return False


async def send_sms(to: str, body: str) -> bool:
    if not settings.twilio_account_sid or not settings.twilio_auth_token:
        logger.warning("Twilio not configured — skipping SMS to %s", to)
        return False
    try:
        # Import only if configured to avoid hard dependency
        from twilio.rest import Client  # type: ignore
        loop = asyncio.get_event_loop()
        client = Client(settings.twilio_account_sid, settings.twilio_auth_token)
        await loop.run_in_executor(
            None,
            lambda: client.messages.create(body=body, from_=settings.twilio_from_number, to=to),
        )
        logger.info("SMS sent to %s", to)
        return True
    except ImportError:
        logger.warning("twilio package not installed — skipping SMS")
        return False
    except Exception as exc:
        logger.error("SMS delivery failed to %s: %s", to, exc)
        return False


def invite_email_html(name: str, otp: str, accept_url: str, org_name: str) -> str:
    return f"""
<!DOCTYPE html>
<html>
<body style="font-family:sans-serif;background:#0f1117;color:#e2e8f0;padding:40px;">
  <div style="max-width:480px;margin:auto;background:#1a1f2e;border-radius:12px;padding:32px;border:1px solid #2d3748;">
    <h2 style="margin:0 0 8px;color:#fff;">You've been invited to {org_name}</h2>
    <p style="color:#94a3b8;margin:0 0 24px;">Hi {name}, verify your email to accept the invitation.</p>
    <div style="background:#0f1117;border-radius:8px;padding:20px;text-align:center;margin-bottom:24px;">
      <p style="color:#94a3b8;font-size:13px;margin:0 0 8px;">Your email verification code</p>
      <p style="font-size:36px;font-weight:700;letter-spacing:8px;color:#6366f1;margin:0;">{otp}</p>
      <p style="color:#64748b;font-size:12px;margin:8px 0 0;">Expires in 30 minutes</p>
    </div>
    <a href="{accept_url}" style="display:block;background:#6366f1;color:#fff;text-align:center;padding:12px;border-radius:8px;text-decoration:none;font-weight:600;">
      Accept Invitation
    </a>
    <p style="color:#475569;font-size:12px;margin:16px 0 0;">
      Or go to: <span style="color:#6366f1;">{accept_url}</span>
    </p>
  </div>
</body>
</html>
"""
