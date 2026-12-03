import json

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings, settings
from app.main import app
from app.modules.assistant.llm import AnthropicClient, LlmError, OpenAICompatibleClient, get_llm
from tests.conftest import PASSWORD, bootstrap, limit_secretary_to_case_access, login
from tests.test_documents import new_case

FILE_KEY = "MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE="
BASE = "https://api.ejemplo-llm.test/openai/v1"


@pytest.fixture
def lawyer(client):
    bootstrap(client)
    login(client)
    return client


@pytest.fixture
def openai_mode(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "openai_compatible")
    monkeypatch.setattr(settings, "llm_base_url", BASE)
    monkeypatch.setattr(settings, "llm_model", "modelo-de-prueba")
    monkeypatch.setattr(settings, "llm_api_key", "clave-de-prueba-no-real")


def client_with(script):
    requests: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        requests.append({"url": str(request.url), "headers": dict(request.headers), "body": body})
        return httpx.Response(200, json=script(len(requests), body))

    return OpenAICompatibleClient(transport=httpx.MockTransport(handler)), requests


@pytest.fixture
def use_llm():
    def install(client):
        app.dependency_overrides[get_llm] = lambda: client

    yield install
    app.dependency_overrides.pop(get_llm, None)


def tool_call(call_id, name, arguments):
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}}


def reply(message, finish="stop"):
    return {"choices": [{"message": message, "finish_reason": finish}]}


def ask(c, message):
    r = c.post("/api/v1/assistant/chat", json={"message": message})
    assert r.status_code == 200, r.text
    return r.json()


def test_request_uses_openai_format_with_bearer_key_and_function_tools(lawyer, use_llm, openai_mode):
    client, requests = client_with(lambda n, b: reply({"role": "assistant", "content": "Hola."}))
    use_llm(client)
    ask(lawyer, "hola")
    sent = requests[0]
    assert sent["url"] == f"{BASE}/chat/completions"
    assert sent["headers"]["authorization"] == "Bearer clave-de-prueba-no-real"
    assert "x-api-key" not in sent["headers"]
    body = sent["body"]
    assert body["model"] == "modelo-de-prueba" and body["messages"][0]["role"] == "system"
    assert body["messages"][1] == {"role": "user", "content": "hola"}
    names = {t["function"]["name"] for t in body["tools"]}
    assert {"count_cases", "case_chronology"} <= names
    assert all(t["type"] == "function" and "properties" in t["function"]["parameters"] for t in body["tools"])


def test_tool_loop_round_trip_with_sources(lawyer, use_llm, openai_mode):
    new_case(lawyer, materia="civil")

    def script(n, body):
        if n == 1:
            return reply({"role": "assistant", "content": None,
                          "tool_calls": [tool_call("call_1", "count_cases", '{"materia": "civil"}')]}, "tool_calls")
        tool_msg = body["messages"][-1]
        assert tool_msg["role"] == "tool" and tool_msg["tool_call_id"] == "call_1" and '"count": 1' in tool_msg["content"]
        assistant_msg = body["messages"][-2]
        assert assistant_msg["role"] == "assistant" and assistant_msg["tool_calls"][0]["id"] == "call_1"
        return reply({"role": "assistant", "content": "Tienes 1 causa civil."})

    client, requests = client_with(script)
    use_llm(client)
    r = ask(lawyer, "cuantas causas civiles tengo")
    assert r["mode"] == "llm" and r["answer"] == "Tienes 1 causa civil." and r["grounded"] is True
    assert r["sources"] == [{"type": "cases_query"}] and len(requests) == 2


def test_malformed_tool_arguments_do_not_crash_and_reach_the_model_as_errors(lawyer, use_llm, openai_mode):
    seen = {}

    def script(n, body):
        if n == 1:
            return reply({"role": "assistant", "content": None, "tool_calls": [
                tool_call("a", "count_cases", "{no es json"), tool_call("b", "count_cases", '"solo un texto"')]}, "tool_calls")
        seen["tools"] = [m for m in body["messages"] if m["role"] == "tool"]
        return reply({"role": "assistant", "content": "No pude consultar."})

    client, _ = client_with(script)
    use_llm(client)
    r = ask(lawyer, "cuantas causas tengo")
    assert all(m["content"].startswith("Error:") for m in seen["tools"]) and len(seen["tools"]) == 2
    assert r["grounded"] is False


def test_model_cannot_call_unknown_tools_or_read_hidden_cases(lawyer, use_llm, openai_mode):
    limit_secretary_to_case_access()
    case_id = new_case(lawyer, is_restricted=True)
    lawyer.post("/api/v1/users", json={
        "email": "s@a.cl", "full_name": "Secretaria", "password": PASSWORD, "role": "secretaria"})
    sec = TestClient(app)
    login(sec, "s@a.cl")
    seen = {}

    def script(n, body):
        if n == 1:
            return reply({"role": "assistant", "content": None, "tool_calls": [
                tool_call("a", "case_chronology", json.dumps({"case_id": case_id})),
                tool_call("b", "borrar_todo", "{}")]}, "tool_calls")
        seen["tools"] = [m["content"] for m in body["messages"] if m["role"] == "tool"]
        return reply({"role": "assistant", "content": "Sin acceso."})

    client, _ = client_with(script)
    use_llm(client)
    r = ask(sec, "dame la cronologia")
    assert all(c.startswith("Error:") for c in seen["tools"]) and "Caso" not in " ".join(seen["tools"])
    assert r["grounded"] is False


@pytest.mark.parametrize("response", [
    httpx.Response(500, json={"error": "falla"}),
    httpx.Response(200, json={"sin": "choices"}),
    httpx.Response(200, text="no es json"),
])
def test_provider_failures_fall_back_to_rules_and_say_so(lawyer, use_llm, openai_mode, response):
    use_llm(OpenAICompatibleClient(transport=httpx.MockTransport(lambda r: response)))
    r = ask(lawyer, "muestrame las tareas pendientes")
    assert r["mode"] == "rules" and r["notice"].startswith("llm_unavailable")


def test_tool_loop_is_bounded(lawyer, use_llm, openai_mode, monkeypatch):
    monkeypatch.setattr(settings, "llm_max_tool_rounds", 3)
    always_call = lambda n, b: reply({"role": "assistant", "content": None, "tool_calls": [
        tool_call(f"c{n}", "pending_tasks", "{}")]}, "tool_calls")
    client, requests = client_with(always_call)
    use_llm(client)
    r = ask(lawyer, "tareas")
    assert len(requests) == 3 and "No pude completar" in r["answer"]


def test_get_llm_selects_the_configured_provider(monkeypatch):
    assert get_llm() is None
    monkeypatch.setattr(settings, "llm_enabled", True)
    assert isinstance(get_llm(), AnthropicClient)
    monkeypatch.setattr(settings, "llm_provider", "openai_compatible")
    assert isinstance(get_llm(), OpenAICompatibleClient)


def test_llm_configuration_is_validated_at_startup():
    base = {"secret_key": "x" * 40, "file_key": FILE_KEY}
    with pytest.raises(ValidationError):
        Settings(**base, llm_enabled=True)
    with pytest.raises(ValidationError):
        Settings(**base, llm_enabled=True, llm_api_key="k", llm_provider="openai_compatible")
    with pytest.raises(ValidationError):
        Settings(**base, llm_enabled=True, llm_api_key="k", llm_provider="openai_compatible", llm_base_url=BASE)
    ok = Settings(**base, llm_enabled=True, llm_api_key="k", llm_provider="openai_compatible",
                  llm_base_url=BASE, llm_model="m")
    assert ok.effective_llm_model == "m"
    assert Settings(**base, llm_enabled=True, anthropic_api_key="k").effective_llm_model == "claude-sonnet-5-5"
    assert Settings(**base).llm_enabled is False


def test_llm_error_type_is_distinct_from_programming_errors():
    with pytest.raises(LlmError):
        OpenAICompatibleClient(transport=httpx.MockTransport(lambda r: httpx.Response(401))).complete(
            [{"role": "user", "content": "x"}], [])


def test_rate_limit_with_short_retry_after_is_retried_once(lawyer, use_llm, openai_mode, monkeypatch):
    sleeps = []
    monkeypatch.setattr("app.modules.assistant.llm.time.sleep", sleeps.append)
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "2"}, json={"error": "limite"})
        return httpx.Response(200, json=reply({"role": "assistant", "content": "Listo."}))

    use_llm(OpenAICompatibleClient(transport=httpx.MockTransport(handler)))
    assert ask(lawyer, "hola")["answer"] == "Listo." and sleeps == [2.0] and len(calls) == 2


def test_rate_limit_with_long_wait_or_repeated_429_falls_back_to_rules(lawyer, use_llm, openai_mode, monkeypatch):
    sleeps = []
    monkeypatch.setattr("app.modules.assistant.llm.time.sleep", sleeps.append)
    long_wait = httpx.Response(429, headers={"retry-after": "120"}, json={})
    use_llm(OpenAICompatibleClient(transport=httpx.MockTransport(lambda r: long_wait)))
    first = ask(lawyer, "muestrame las tareas pendientes")
    assert first["mode"] == "rules" and sleeps == []

    twice = httpx.Response(429, headers={"retry-after": "1"}, json={})
    use_llm(OpenAICompatibleClient(transport=httpx.MockTransport(lambda r: twice)))
    assert ask(lawyer, "muestrame las tareas pendientes")["mode"] == "rules" and sleeps == [1.0]
