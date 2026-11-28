from unittest import mock

from app.core import mail
from app.core.config import settings


def _send(port: int):
    with mock.patch.object(settings, "smtp_host", "smtp.example.cl"), mock.patch.object(settings, "smtp_port", port), \
         mock.patch.object(settings, "smtp_user", "u"), mock.patch.object(settings, "smtp_password", "p"), \
         mock.patch("smtplib.SMTP") as plain, mock.patch("smtplib.SMTP_SSL") as implicit:
        mail.SmtpMailer().send("a@b.cl", "Asunto", "Cuerpo")
    return plain, implicit


def test_port_587_uses_starttls():
    plain, implicit = _send(587)
    implicit.assert_not_called()
    plain.return_value.starttls.assert_called_once()
    plain.return_value.send_message.assert_called_once()


def test_port_465_uses_implicit_tls():
    plain, implicit = _send(465)
    plain.assert_not_called()
    assert implicit.call_args.kwargs["context"] is not None
    implicit.return_value.login.assert_called_once_with("u", "p")
    implicit.return_value.send_message.assert_called_once()
