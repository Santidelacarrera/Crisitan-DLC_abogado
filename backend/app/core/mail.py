import smtplib
import ssl
from email.message import EmailMessage
from typing import Protocol

from app.core.config import settings


class Mailer(Protocol):
    def send(self, to: str, subject: str, body: str) -> None: ...


class SmtpMailer:
    def send(self, to: str, subject: str, body: str) -> None:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = settings.smtp_from, to, subject
        msg.set_content(body)
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password or "")
            smtp.send_message(msg)


def get_mailer() -> Mailer | None:
    """None cuando no hay SMTP configurado: la recuperacion por correo queda deshabilitada, no simulada."""
    return SmtpMailer() if settings.smtp_host else None
