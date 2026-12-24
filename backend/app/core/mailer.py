"""Plain-text email over SMTP. Off until `SMTP_HOST` is set."""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import Settings

logger = logging.getLogger("bhashabench.mail")

IMPLICIT_TLS_PORT = 465
TIMEOUT_SECONDS = 15


def send(settings: Settings, *, to: str, subject: str, body: str) -> None:
    """Send one message. A failure is logged without the address or the body,
    which carries a sign-in link; the person can ask for another."""
    try:
        message = EmailMessage()
        message["From"] = settings.email_from
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body)
        host, port = settings.smtp_host, settings.smtp_port
        context = ssl.create_default_context()
        with (
            smtplib.SMTP_SSL(host, port, timeout=TIMEOUT_SECONDS, context=context)
            if port == IMPLICIT_TLS_PORT
            else smtplib.SMTP(host, port, timeout=TIMEOUT_SECONDS)
        ) as smtp:
            if settings.smtp_starttls and port != IMPLICIT_TLS_PORT:
                smtp.starttls(context=context)
            if settings.smtp_username:
                smtp.login(settings.smtp_username, settings.smtp_password.get_secret_value())
            # The one address, not whatever the header parses to: an account
            # named "a@x.com, b@y.com" must not become two recipients.
            smtp.send_message(message, to_addrs=[to])
    except (OSError, smtplib.SMTPException, ValueError) as exc:
        logger.warning("mail.not_sent", extra={"error": type(exc).__name__})


__all__ = ["send"]
