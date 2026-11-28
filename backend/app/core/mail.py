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
        context = ssl.create_default_context()
        # 465 es TLS desde el primer byte; cualquier otro puerto exige STARTTLS. Nunca se envia en texto plano.
        if settings.smtp_port == 465:
            smtp = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15, context=context)
        else:
            smtp = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
            smtp.starttls(context=context)
        with smtp:
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password or "")
            smtp.send_message(msg)


def get_mailer() -> Mailer | None:
    """None cuando no hay SMTP configurado: la recuperacion por correo queda deshabilitada, no simulada."""
    return SmtpMailer() if settings.smtp_host else None
