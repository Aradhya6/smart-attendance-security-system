"""
SMTP email delivery service for authentication OTPs.
Reads all SMTP configuration exclusively from environment settings.
"""
from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from backend.app.core.config import get_settings

logger = logging.getLogger(__name__)


class EmailDeliveryError(RuntimeError):
    """Raised when SMTP is unconfigured or delivery fails."""


def send_password_reset_otp_email(to_email: str, otp: str, username: str) -> None:
    """
    Send a 6-digit password reset OTP email via configured SMTP server.
    Never logs the OTP value or SMTP credentials.
    """
    settings = get_settings()
    if not settings.smtp_host:
        raise EmailDeliveryError(
            "Email delivery is not configured (missing SMTP_HOST in .env)."
        )

    sender = settings.smtp_from_email or settings.smtp_user
    if not sender:
        raise EmailDeliveryError(
            "Email sender address is not configured (missing SMTP_FROM_EMAIL or SMTP_USER in .env)."
        )

    msg = EmailMessage()
    msg["Subject"] = "Smart Attendance & Security — Password Reset Code"
    msg["From"] = sender
    msg["To"] = to_email
    msg.set_content(
        f"Hello {username},\n\n"
        f"Your 6-digit verification code for Smart Attendance & Security is:\n\n"
        f"    {otp}\n\n"
        f"This code expires in {settings.otp_expiry_seconds // 60} minutes and can only be used once.\n"
        f"If you did not request a password reset, please ignore this email.\n"
    )

    try:
        if settings.smtp_use_ssl:
            with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15) as server:
                if settings.smtp_user and settings.smtp_password:
                    server.login(settings.smtp_user, settings.smtp_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
                if settings.smtp_use_tls:
                    server.starttls()
                if settings.smtp_user and settings.smtp_password:
                    server.login(settings.smtp_user, settings.smtp_password)
                server.send_message(msg)
        logger.info("Password reset OTP email dispatched to %s", to_email)
    except Exception as exc:
        logger.error("SMTP delivery failed for %s: %s", to_email, exc)
        raise EmailDeliveryError("Failed to send verification email via SMTP.") from exc
