"""Modo sin LLM con preguntas libres (understand.py) y respaldo entre proveedores LLM."""
import json
import os

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.modules.assistant import understand
from app.modules.assistant.llm import OpenAICompatibleClient, get_fallback_llm, get_llm
from evals.questions import ROUTING_NATURAL
from tests.conftest import PASSWORD, bootstrap, limit_secretary_to_case_access, login
from tests.test_assistant import _two_cases_with_docs
from tests.test_documents import make_pdf, upload


@pytest.fixture
def lawyer(client):
    bootstrap(client)
    login(client)
    return client


def ask(c, message, focus=None):
    body = {"message": message, **({"focus": focus} if focus else {})}
    r = c.post("/api/v1/assistant/chat", json=body)
    assert r.status_code == 200
    return r.json()


def test_free_questions_reach_the_right_action_without_embeddings(capsys):
    hits = [(q, t) for q, t in ROUTING_NATURAL if understand.intent(q) == t]
    with capsys.disabled():
        print(f"\n[understand sin embeddings] {len(hits)}/{len(ROUTING_NATURAL)}")
        for q, t in ROUTING_NATURAL:
            if understand.intent(q) != t:
                print(f"  fallo: {q!r} -> {understand.intent(q)} (esperada {t})")
    assert len(hits) / len(ROUTING_NATURAL) >= 0.75
    assert understand.intent("zzz qwerty") is None


@pytest.mark.skipif(os.environ.get("EMBEDDINGS_TESTS") != "1", reason="usa el modelo local real (EMBEDDINGS_TESTS=1)")
def test_free_questions_reach_the_right_action_with_the_local_model(monkeypatch, capsys):
    monkeypatch.setattr(settings, "embeddings_enabled", True)
    monkeypatch.setattr(settings, "embeddings_cache_dir", os.environ.get("EMBEDDINGS_CACHE_DIR", ".models"))
    hits = [(q, t) for q, t in ROUTING_NATURAL if understand.intent(q) == t]
    with capsys.disabled():
        print(f"\n[understand con embeddings] {len(hits)}/{len(ROUTING_NATURAL)}")
        for q, t in ROUTING_NATURAL:
            if understand.intent(q) != t:
                print(f"  fallo: {q!r} -> {understand.intent(q)} (esperada {t})")
    assert len(hits) / len(ROUTING_NATURAL) >= 0.85


def test_case_named_in_free_words_gets_its_overview(lawyer):
    sensors, *_ = _two_cases_with_docs(lawyer)
    r = ask(lawyer, "como va lo de la red de sensores?")
    assert r["mode"] == "rules" and r["tool"] == "case_overview"
    assert "Causa Red de sensores" in r["answer"] and "sensores.pdf" in r["answer"] and "Arriendo" not in r["answer"]
    assert r["focus"]["case_ids"][0] == sensors


def test_document_is_resolved_by_its_name_and_figures_are_shown(lawyer):
    _two_cases_with_docs(lawyer)
    r = ask(lawyer, "cuanta plata dice el contrato de arriendo?")
    assert r["tool"] == "extract_numbers" and "arriendo.pdf" in r["answer"] and "3.200.000" in r["answer"]
    assert "12.500.000" not in r["answer"]


def test_follow_up_uses_the_document_in_focus(lawyer):
    _, _, d1, _ = _two_cases_with_docs(lawyer)
    r = ask(lawyer, "leeme el texto del documento", focus={"case_ids": [], "document_ids": [d1]})
    assert r["tool"] == "read_document" and "Valor total del contrato: $ 12.500.000" in r["answer"]


def test_ambiguous_case_asks_which_one(lawyer):
    for name in ("Soto con Banco", "Soto con Isapre"):
        cid = lawyer.post("/api/v1/clients", json={"name": "Cliente " + name}).json()["id"]
        lawyer.post("/api/v1/cases", json={"name": name, "client_id": cid})
    r = ask(lawyer, "resumen del juicio de soto")
    assert r["tool"] is None and "varias causas" in r["answer"]
    assert "Soto con Banco" in r["answer"] and "Soto con Isapre" in r["answer"]


def test_requests_this_mode_cannot_do_are_declined_plainly(lawyer):
    r = ask(lawyer, "redactame un escrito de apelacion")
    assert r["tool"] is None and "requiere la IA externa" in r["answer"]


def test_free_questions_respect_case_visibility(lawyer):
    limit_secretary_to_case_access()
    cid = lawyer.post("/api/v1/clients", json={"name": "Cliente Reservado"}).json()["id"]
    case_id = lawyer.post("/api/v1/cases", json={"name": "Herencia Valdivieso", "client_id": cid, "is_restricted": True}).json()["id"]
    doc = upload(lawyer, make_pdf(["Inventario de bienes: $ 90.000.000."]), "inventario.pdf").json()["id"]
    lawyer.post(f"/api/v1/documents/{doc}/approve", json={"case_id": case_id})
    lawyer.post("/api/v1/users", json={"email": "s@a.cl", "full_name": "Secretaria", "password": PASSWORD, "role": "secretaria"})
    sec = TestClient(app)
    login(sec, "s@a.cl")
    r = ask(sec, "como va la herencia valdivieso")
    assert "Valdivieso" not in r["answer"] and "90.000.000" not in r["answer"]


def _openai(handler, model):
    return OpenAICompatibleClient(transport=httpx.MockTransport(handler), base_url="https://llm.test/v1", api_key="k", model=model)


def test_fallback_provider_answers_when_the_primary_fails(lawyer, monkeypatch):
    seen = []

    def failing(request):
        seen.append("primario")
        return httpx.Response(429, json={"error": "cuota agotada"})

    def working(request):
        seen.append(json.loads(request.content)["model"])
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "No hay tareas pendientes."}}]})

    app.dependency_overrides[get_llm] = lambda: _openai(failing, "principal")
    app.dependency_overrides[get_fallback_llm] = lambda: _openai(working, "respaldo")
    try:
        r = ask(lawyer, "que tareas tengo?")
    finally:
        app.dependency_overrides.pop(get_llm, None)
        app.dependency_overrides.pop(get_fallback_llm, None)
    assert r["mode"] == "llm" and seen == ["primario", "respaldo"]
    entry = next(a for a in lawyer.get("/api/v1/audit").json() if a["action"] == "assistant.llm_chat")
    assert entry["detail"]["model"] == "respaldo"


def test_a_momentary_overload_is_retried_once_before_falling_back(lawyer):
    statuses = iter([503, 200])

    def flaky(request):
        if next(statuses) == 503:
            return httpx.Response(503, json={"error": "alta demanda"})
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "No hay tareas pendientes."}}]})

    app.dependency_overrides[get_llm] = lambda: _openai(flaky, "principal")
    try:
        r = ask(lawyer, "que tareas tengo?")
    finally:
        app.dependency_overrides.pop(get_llm, None)
    assert r["mode"] == "llm" and r["answer"] == "No hay tareas pendientes."


def test_fallback_is_only_built_when_fully_configured(monkeypatch):
    monkeypatch.setattr(settings, "llm_enabled", True)
    monkeypatch.setattr(settings, "llm_fallback_base_url", "https://api.groq.com/openai/v1")
    monkeypatch.setattr(settings, "llm_fallback_model", "openai/gpt-oss-120b")
    assert get_fallback_llm() is None
    monkeypatch.setattr(settings, "llm_fallback_api_key", "clave-de-prueba")
    fallback = get_fallback_llm()
    assert isinstance(fallback, OpenAICompatibleClient) and fallback.model == "openai/gpt-oss-120b"


def test_reasoning_effort_replaces_temperature(monkeypatch):
    sent = []
    client = _openai(lambda r: sent.append(json.loads(r.content)) or httpx.Response(
        200, json={"choices": [{"message": {"content": "ok"}}]}), "m")
    client.generate("s", "u")
    monkeypatch.setattr(settings, "llm_reasoning_effort", "high")
    client.generate("s", "u")
    assert sent[0]["temperature"] == 0 and "reasoning_effort" not in sent[0]
    assert sent[1]["reasoning_effort"] == "high" and "temperature" not in sent[1]
