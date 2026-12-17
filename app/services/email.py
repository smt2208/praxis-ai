"""
app/services/email.py

Email sending service using Resend SDK.
https://resend.com/docs/send-with-python

Public API:
  - send_verification_email(to_email, token)
  - send_password_reset_email(to_email, token)
"""
import logging
from pathlib import Path

from app.config import get_settings

logger = logging.getLogger(__name__)

_TEMPLATES_DIR = Path(__file__).parent.parent / "templates"


def _mask_token(token: str) -> str:
    """Return a log-safe masked preview of a secret token."""
    return f"{token[:4]}...{token[-4:]}" if len(token) > 8 else "[REDACTED]"


def _render_template(template_name: str, placeholder: str, url: str, fallback_html: str) -> str:
    """Load an HTML email template and substitute its URL placeholder."""
    template_path = _TEMPLATES_DIR / template_name
    try:
        return template_path.read_text(encoding="utf-8").replace(placeholder, url)
    except Exception as exc:
        logger.error("[email] Failed to read template %s: %s", template_path, exc)
        return fallback_html


def _send_email(
    *,
    to_email: str,
    subject: str,
    html: str,
    log_label: str,
    fallback_path: str,
    token: str,
) -> None:
    """Send an HTML email via Resend, or log a masked link if RESEND_API_KEY is unset."""
    settings = get_settings()

    if not settings.resend_api_key:
        logger.warning(
            "[email] RESEND_API_KEY not set. %s link generated for %s: %s%s?token=%s",
            log_label,
            to_email,
            settings.app_base_url,
            fallback_path,
            _mask_token(token),
        )
        return

    try:
        import resend

        resend.api_key = settings.resend_api_key
        sender = (
            f"{settings.resend_from_name} <{settings.resend_from_email}>"
            if settings.resend_from_name
            else settings.resend_from_email
        )
        resend.Emails.send({
            "from": sender,
            "to": [to_email],
            "subject": subject,
            "html": html,
        })
        logger.info("[email] %s email sent to %s", log_label, to_email)
    except Exception as exc:
        logger.error("[email] Failed to send %s email to %s: %s", log_label.lower(), to_email, exc)


def send_verification_email(to_email: str, token: str) -> None:
    """Send an account verification email to the user."""
    settings = get_settings()
    verify_url = f"{settings.app_base_url}/verify-email?token={token}"
    html = _render_template(
        template_name="verify_email.html",
        placeholder="{{VERIFY_URL}}",
        url=verify_url,
        fallback_html=f'<p>Click to verify: <a href="{verify_url}">Verify Email</a></p>',
    )
    _send_email(
        to_email=to_email,
        subject="Verify your Praxis account",
        html=html,
        log_label="Verification",
        fallback_path="/verify-email",
        token=token,
    )


def send_password_reset_email(to_email: str, token: str) -> None:
    """Send a password reset email with a one-time reset link (valid for 30 minutes)."""
    settings = get_settings()
    reset_url = f"{settings.app_base_url}/reset-password?token={token}"
    html = _render_template(
        template_name="reset_password.html",
        placeholder="{{RESET_URL}}",
        url=reset_url,
        fallback_html=f'<p>Click to reset your password: <a href="{reset_url}">Reset Password</a></p>',
    )
    _send_email(
        to_email=to_email,
        subject="Reset your Praxis password",
        html=html,
        log_label="Password reset",
        fallback_path="/reset-password",
        token=token,
    )
