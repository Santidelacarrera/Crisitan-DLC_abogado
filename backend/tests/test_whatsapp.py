import hashlib
import hmac
import json
import time

import httpx
import pyotp
import pytest
from sqlalchemy import text

from app.core.config import settings
from app.modules.whatsapp import client as wa_client, router as wa_router
from app.modules.whatsapp.client import WhatsAppClient, split_text
from tests.conftest import admin_engine, bootstrap, login

SECRET = "app-secret-ficticio"
NUMBER = "56911112222"


@pytest.fixture
def sent(monkeypatch):
    for key, value in {"whatsapp_enabled": True, "whatsapp_verify_token": "verificar", "whatsapp_app_secret": SECRET,
                       "whatsapp_access_token": "token-ficticio", "whatsapp_phone_number_id": "123"}.items():
        monkeypatch.setattr(settings, key, value)
    outbox: list[dict] = []

    def meta(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer token-ficticio"
        outbox.append(json.loads(request.content))
        return httpx.Response(200, json={"messages": [{"id": f"wamid.out{len(outbox)}"}]})

    monkeypatch.setattr(wa_router, "get_client", lambda: WhatsAppClient(transport=httpx.MockTransport(meta)))
    return outbox


@pytest.fixture
def lawyer(client):
    bootstrap(client)
    login(client)
    return client


def link(c, number=NUMBER) -> None:
    secret = c.post("/api/v1/auth/mfa/setup").json()["secret"]
    totp = pyotp.TOTP(secret)
    c.post("/api/v1/auth/mfa/enable", json={"code": totp.now()})
    # El codigo usado para activar MFA no se acepta dos veces: se usa el del siguiente intervalo.
    r = c.post("/api/v1/whatsapp/link", json={"number": f"+{number[:2]} {number[2:]}", "code": totp.at(time.time() + 30)})
    assert r.status_code == 200, r.text
    assert r.json()["whatsapp_number"] == number


def deliver(c, body_text: str | None = None, sender=NUMBER, wamid="wamid.in1", kind="text", secret=SECRET):
    message = {"from": sender, "id": wamid, "timestamp": "1765000000", "type": kind}
    if kind == "text":
        message["text"] = {"body": body_text}
    else:
        message[kind] = {"id": "media-1", "mime_type": "audio/ogg"}
    payload = {"object": "whatsapp_business_account",
               "entry": [{"id": "1", "changes": [{"field": "messages", "value": {"messages": [message]}}]}]}
    raw = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return c.post("/api/v1/whatsapp/webhook", content=raw,
                  headers={"content-type": "application/json", "x-hub-signature-256": sig})


def stored_bodies() -> list[str]:
    with admin_engine.connect() as conn:
        return list(conn.execute(text("SELECT body_enc FROM whatsapp_messages ORDER BY id")).scalars())


def test_webhook_verification_needs_the_token(client, sent):
    ok = client.get("/api/v1/whatsapp/webhook",
                    params={"hub.mode": "subscribe", "hub.verify_token": "verificar", "hub.challenge": "1158201444"})
    assert ok.status_code == 200 and ok.text == "1158201444"
    bad = client.get("/api/v1/whatsapp/webhook",
                     params={"hub.mode": "subscribe", "hub.verify_token": "otro", "hub.challenge": "1"})
    assert bad.status_code == 403


def test_disabled_channel_is_not_reachable(client):
    assert client.post("/api/v1/whatsapp/webhook", json={}).status_code == 404


def test_unsigned_or_forged_payload_is_rejected(lawyer, sent):
    link(lawyer)
    assert deliver(lawyer, "tareas pendientes", secret="otro-secreto").status_code == 403
    assert lawyer.post("/api/v1/whatsapp/webhook", json={"entry": []}).status_code == 403
    assert sent == []


def test_linked_user_gets_a_read_only_answer_and_history_is_encrypted(lawyer, sent):
    link(lawyer)
    lawyer.post("/api/v1/tasks", json={"title": "Preparar alegato ficticio"})
    assert deliver(lawyer, "tareas pendientes").status_code == 200
    assert len(sent) == 1 and sent[0]["to"] == NUMBER
    assert "Preparar alegato ficticio" in sent[0]["text"]["body"] and "Solo lectura" in sent[0]["text"]["body"]
    bodies = stored_bodies()
    assert len(bodies) == 2 and all("alegato" not in b for b in bodies)
    log = lawyer.get("/api/v1/audit").text
    assert "whatsapp.message" in log and "alegato" not in log


def test_redelivered_message_is_answered_once(lawyer, sent):
    link(lawyer)
    deliver(lawyer, "tareas pendientes")
    deliver(lawyer, "tareas pendientes")
    assert len(sent) == 1


def test_unknown_number_gets_no_reply(lawyer, sent):
    link(lawyer)
    deliver(lawyer, "tareas pendientes", sender="56999999999")
    assert sent == [] and stored_bodies() == []


def test_deactivated_user_loses_the_channel(lawyer, sent):
    link(lawyer)
    with admin_engine.begin() as conn:
        conn.execute(text("UPDATE users SET is_active = false"))
    deliver(lawyer, "tareas pendientes")
    assert sent == []


def test_voice_note_gets_text_only_notice(lawyer, sent):
    link(lawyer)
    deliver(lawyer, kind="audio")
    assert "solo entiendo mensajes de texto" in sent[0]["text"]["body"]


def test_linking_requires_mfa_and_can_be_undone(lawyer):
    r = lawyer.post("/api/v1/whatsapp/link", json={"number": NUMBER, "code": "123456"})
    assert r.status_code == 409 and r.json()["detail"] == "mfa_required"
    link(lawyer)
    assert lawyer.delete("/api/v1/whatsapp/link").json()["whatsapp_number"] is None


def test_long_answers_are_split_under_the_meta_limit():
    parts = split_text("linea\n" * 2000)
    assert len(parts) == 3 and all(len(p) <= wa_client.MAX_TEXT for p in parts)


def test_a_number_belongs_to_one_user_across_organizations(lawyer, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    link(lawyer)
    monkeypatch.setattr(settings, "allow_org_signup", True)
    other = TestClient(app)
    bootstrap(other, org="Estudio B", email="b@b.cl")
    login(other, "b@b.cl")
    totp = pyotp.TOTP(other.post("/api/v1/auth/mfa/setup").json()["secret"])
    other.post("/api/v1/auth/mfa/enable", json={"code": totp.now()})
    r = other.post("/api/v1/whatsapp/link", json={"number": NUMBER, "code": totp.at(time.time() + 30)})
    assert r.status_code == 409 and r.json()["detail"] == "number_taken"
