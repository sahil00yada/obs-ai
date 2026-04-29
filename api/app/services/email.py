import logging
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

from app.config import settings

logger = logging.getLogger(__name__)


async def send_password_reset_email(to_email: str, reset_url: str) -> None:
    subject = "Reset your ObsAI password"
    body_html = f"""
<html><body style="font-family:sans-serif;background:#0d1117;color:#e6edf3;padding:32px">
  <div style="max-width:480px;margin:auto;background:#161b22;border:1px solid #30363d;border-radius:12px;padding:32px">
    <h2 style="margin-top:0">Reset your password</h2>
    <p style="color:#8b949e">We received a request to reset the password for your ObsAI account.</p>
    <p style="color:#8b949e">Click the button below to set a new password. This link expires in <strong style="color:#e6edf3">1 hour</strong>.</p>
    <a href="{reset_url}"
       style="display:inline-block;margin:16px 0;padding:12px 24px;background:#2563eb;color:#fff;border-radius:8px;text-decoration:none;font-weight:600">
      Reset password
    </a>
    <p style="color:#8b949e;font-size:12px">If you didn't request this, ignore this email — your password won't change.</p>
    <hr style="border-color:#30363d;margin:24px 0">
    <p style="color:#8b949e;font-size:11px">ObsAI · {settings.app_base_url}</p>
  </div>
</body></html>"""

    if not settings.smtp_host:
        logger.warning("SMTP not configured. Password reset link: %s", reset_url)
        return

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = settings.smtp_from
    msg["To"] = to_email
    msg.attach(MIMEText(body_html, "html"))

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as smtp:
            smtp.ehlo()
            smtp.starttls()
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.sendmail(settings.smtp_from, to_email, msg.as_string())
        logger.info("Password reset email sent to %s", to_email)
    except Exception as e:
        logger.exception("Failed to send password reset email: %s", e)
        raise
