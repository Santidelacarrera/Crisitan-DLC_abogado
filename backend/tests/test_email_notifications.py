from datetime import datetime, timedelta, timezone

import pytest

from app.core.db import system_session
from app.modules.calendar.service import generate_reminders, send_email_digests
from tests.conftest import PASSWORD, bootstrap, login

SECRET_TITLE = "Audiencia confidencial caso Perez"


@pytest.fixture
def lawyer(client):
    bootstrap(client)
    login(client)
    return client


def make_reminder(c):
    soon = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    c.post("/api/v1/events", json={"kind": "audiencia", "title": SECRET_TITLE, "starts_at": soon,
                                   "remind_minutes_before": 180})
    with system_session() as db:
        assert generate_reminders(db) == 1


class FailingMailer:
    def send(self, to, subject, body):
        raise ConnectionError("smtp caido")


def test_digest_is_generic_sent_once_and_leaks_no_case_data(lawyer, outbox):
    make_reminder(lawyer)
    with system_session() as db:
        assert send_email_digests(db, outbox) == 1
        assert send_email_digests(db, outbox) == 0
    to, subject, body = outbox.sent[0]
    assert to == "abogado@a.cl" and "1 notificacion" in body and "/notifications" in body
    assert SECRET_TITLE not in body and "Perez" not in subject + body


def test_user_can_opt_out_of_email(lawyer, outbox):
    r = lawyer.patch("/api/v1/auth/preferences", json={"email_notifications": False})
    assert r.json()["email_notifications"] is False
    make_reminder(lawyer)
    with system_session() as db:
        assert send_email_digests(db, outbox) == 0
    assert outbox.sent == []
    lawyer.patch("/api/v1/auth/preferences", json={"email_notifications": True})
    with system_session() as db:
        assert send_email_digests(db, outbox) == 1


def test_read_notifications_are_not_emailed(lawyer, outbox):
    make_reminder(lawyer)
    for n in lawyer.get("/api/v1/notifications").json():
        lawyer.post(f"/api/v1/notifications/{n['id']}/read")
    with system_session() as db:
        assert send_email_digests(db, outbox) == 0


def test_failed_delivery_is_retried_not_lost(lawyer, outbox):
    make_reminder(lawyer)
    with system_session() as db:
        assert send_email_digests(db, FailingMailer()) == 0
    with system_session() as db:
        assert send_email_digests(db, outbox) == 1


def test_deactivated_users_receive_nothing(lawyer, outbox):
    uid = lawyer.post("/api/v1/users", json={
        "email": "s@a.cl", "full_name": "Secretaria", "password": PASSWORD, "role": "secretaria"}).json()["id"]
    with system_session() as db:
        from app.modules.calendar.models import Notification
        from app.modules.identity.models import User

        db.add(Notification(organization_id=1, user_id=uid, kind="event_reminder", message="x"))
        db.get(User, uid).is_active = False
        db.commit()
        assert send_email_digests(db, outbox) == 0


def test_features_reports_email_notifications_only_when_enabled(client, monkeypatch, outbox):
    from app.core.config import settings

    assert client.get("/api/v1/auth/features").json()["email_notifications"] is False
    monkeypatch.setattr(settings, "smtp_host", "smtp.ejemplo.cl")
    assert client.get("/api/v1/auth/features").json() == {"password_reset": True, "email_notifications": False, "whatsapp": False}
    monkeypatch.setattr(settings, "notify_email", True)
    assert client.get("/api/v1/auth/features").json()["email_notifications"] is True
