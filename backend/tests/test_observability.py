import json
import logging

from fastapi import Request
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.net import client_ip
from app.main import app
from tests.conftest import PASSWORD, bootstrap, login


def fake_request(headers: dict[str, str], host: str = "10.0.0.9") -> Request:
    scope = {"type": "http", "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
             "client": (host, 1234)}
    return Request(scope)


def test_client_ip_ignores_forwarded_header_unless_proxy_is_trusted(monkeypatch):
    request = fake_request({"x-forwarded-for": "1.1.1.1, 203.0.113.7"})
    monkeypatch.setattr(settings, "trusted_proxy_hops", 0)
    assert client_ip(request) == "10.0.0.9"
    monkeypatch.setattr(settings, "trusted_proxy_hops", 1)
    assert client_ip(request) == "203.0.113.7"


def test_client_ip_cannot_be_spoofed_by_prepending_entries(monkeypatch):
    monkeypatch.setattr(settings, "trusted_proxy_hops", 1)
    honest = fake_request({"x-forwarded-for": "203.0.113.7"})
    spoofed = fake_request({"x-forwarded-for": "6.6.6.6, 203.0.113.7"})
    assert client_ip(honest) == client_ip(spoofed) == "203.0.113.7"


def test_rate_limit_is_per_real_client_behind_proxy(client, monkeypatch):
    monkeypatch.setattr(settings, "trusted_proxy_hops", 1)
    bootstrap(client)
    body = {"email": "x@a.cl", "password": "no-importa-123456"}
    for _ in range(30):
        client.post("/api/v1/auth/login", json=body, headers={"x-forwarded-for": "198.51.100.1"})
    blocked = client.post("/api/v1/auth/login", json=body, headers={"x-forwarded-for": "198.51.100.1"})
    other = client.post("/api/v1/auth/login", json=body, headers={"x-forwarded-for": "198.51.100.2"})
    assert blocked.status_code == 429 and other.status_code == 401


def test_response_carries_request_id_and_rejects_unsafe_incoming_ids(client):
    assert len(client.get("/api/health").headers["x-request-id"]) == 32
    good = client.get("/api/health", headers={"x-request-id": "abc-12345678"})
    assert good.headers["x-request-id"] == "abc-12345678"
    bad = client.get("/api/health", headers={"x-request-id": "x\\ninjected"})
    assert bad.headers["x-request-id"] != "x\\ninjected"


def test_access_log_is_json_and_never_contains_query_strings_or_bodies(client, caplog):
    bootstrap(client)
    login(client)
    with caplog.at_level(logging.INFO, logger="orbit.access"):
        client.get("/api/v1/clients", params={"q": "dato-confidencial-123"})
        client.post("/api/v1/auth/login", json={"email": "abogado@a.cl", "password": PASSWORD})
    records = [r for r in caplog.records if r.name == "orbit.access"]
    assert records
    text = " ".join(json.dumps(getattr(r, "fields", {})) for r in records)
    assert "dato-confidencial" not in text and PASSWORD not in text
    assert any(r.fields["route"] == "/api/v1/clients" and r.fields["status"] == 200 for r in records)


def test_metrics_endpoint_is_off_without_token_and_protected_with_it(client, monkeypatch):
    assert client.get("/api/metrics").status_code == 404
    monkeypatch.setattr(settings, "metrics_token", "token-de-metricas-largo-123")
    assert client.get("/api/metrics").status_code == 401
    assert client.get("/api/metrics", headers={"authorization": "Bearer otro"}).status_code == 401
    client.get("/api/health")
    ok = client.get("/api/metrics", headers={"authorization": "Bearer token-de-metricas-largo-123"})
    assert ok.status_code == 200 and "orbit_http_requests_total" in ok.text
    assert "dato" not in ok.text.lower().replace("orbit_http", "")


def test_queue_gauges_report_pending_documents_and_their_age(client, monkeypatch):
    from tests.test_documents import RESOLUCION, make_pdf, upload

    monkeypatch.setattr(settings, "metrics_token", "token-de-metricas-largo-123")
    monkeypatch.setattr(settings, "process_inline", False)
    bootstrap(client)
    login(client)
    headers = {"authorization": "Bearer token-de-metricas-largo-123"}

    def gauge(name: str) -> float:
        text = client.get("/api/metrics", headers=headers).text
        return float(next(l for l in text.splitlines() if l.startswith(name + " ")).split()[1])

    assert gauge("orbit_documents_pending") == 0 and gauge("orbit_documents_oldest_pending_seconds") == 0
    upload(client, make_pdf(RESOLUCION))
    assert gauge("orbit_documents_pending") == 1 and gauge("orbit_documents_oldest_pending_seconds") >= 0
    from app.modules.documents.service import process_queue

    process_queue()
    assert gauge("orbit_documents_pending") == 0


def test_security_headers_are_present_on_every_kind_of_response(client):
    expected = {"x-content-type-options": "nosniff", "x-frame-options": "DENY", "referrer-policy": "no-referrer",
                "cache-control": "no-store"}
    for response in (client.get("/api/health"), client.get("/api/v1/auth/me"), client.get("/api/no-existe"),
                     client.post("/api/v1/auth/login", json={"email": "no-es-correo"})):
        assert {k: response.headers.get(k) for k in expected} == expected, response.status_code
        assert response.headers["x-request-id"]

