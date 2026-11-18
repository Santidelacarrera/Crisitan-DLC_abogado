from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.modules.assistant.planner import plan
from app.modules.assistant.tools import TOOLS
from tests.conftest import PASSWORD, bootstrap, login
from tests.test_documents import make_pdf, new_case, upload


@pytest.fixture
def lawyer(client):
    bootstrap(client)
    login(client)
    return client


def ask(c, message):
    r = c.post("/api/v1/assistant/chat", json={"message": message})
    assert r.status_code == 200, r.text
    return r.json()


def test_planner_maps_questions_to_tools():
    assert plan("Cuantas causas civiles tengo activas?").tool == "count_cases"
    assert plan("Que audiencias tengo esta semana?").tool == "list_events"
    assert plan("Muestrame las tareas pendientes").tool == "pending_tasks"
    assert plan("Cronologia de la causa 7").args == {"case_id": 7}
    assert plan("hazme un cafe") is None
    # Una busqueda que menciona audiencias es una busqueda de documentos; con fechas, es agenda.
    assert plan("busca audiencia de conciliacion").tool == "search_documents"
    assert plan("busca la resolucion donde se cita a audiencia").tool == "search_documents"
    assert plan("busca mis audiencias de esta semana").tool == "list_events"
    assert plan("que audiencias tengo mañana").tool == "list_events"


def test_no_tool_accepts_free_sql():
    for tool in TOOLS.values():
        assert not {"sql", "query_sql", "statement"} & set(tool.args.model_fields)


def test_count_uses_real_data(lawyer):
    new_case(lawyer, materia="civil", admin_state="active")
    new_case(lawyer, materia="penal")
    answer = ask(lawyer, "cuantas causas civiles activas tengo")
    assert answer["tool"] == "count_cases" and "1 expedientes" in answer["answer"]


def test_events_tomorrow(lawyer):
    tomorrow = datetime.now(timezone.utc) + timedelta(days=1)
    lawyer.post("/api/v1/events", json={"kind": "audiencia", "title": "Audiencia preparatoria", "starts_at": tomorrow.isoformat()})
    answer = ask(lawyer, "que audiencias tengo mañana")
    assert "Audiencia preparatoria" in answer["answer"] and answer["sources"][0]["type"] == "event"


def test_document_answers_cite_document_and_page(lawyer):
    case_id = new_case(lawyer)
    doc_id = upload(lawyer, make_pdf(["La demandada debe restituir el inmueble arrendado."])).json()["id"]
    assert "No encontre evidencia" in ask(lawyer, "busca restituir inmueble")["answer"]
    lawyer.post(f"/api/v1/documents/{doc_id}/approve", json={"case_id": case_id})
    answer = ask(lawyer, "busca restituir inmueble")
    assert answer["sources"] == [{"type": "document", "id": doc_id, "page": 1}]


def test_chronology_labels_external_source_as_unofficial(lawyer):
    case_id = new_case(lawyer)
    lawyer.post(f"/api/v1/cases/{case_id}/movements", json={"occurred_on": "2026-01-10", "description": "Presentacion de demanda"})
    lawyer.post(f"/api/v1/judicial/cases/{case_id}/imports", json={
        "observed_at": "2026-11-18T10:00:00Z", "state": "En tramitacion",
        "movements": [{"occurred_on": "2026-02-01", "description": "Se admite a tramitacion"}]})
    answer = ask(lawyer, f"cronologia de la causa {case_id}")
    assert "no oficial" in answer["answer"] and answer["answer"].index("2026-01-10") < answer["answer"].index("2026-02-01")


def test_assistant_respects_permissions_and_visibility(lawyer):
    case_id = new_case(lawyer, is_restricted=True)
    lawyer.post("/api/v1/users", json={
        "email": "s@a.cl", "full_name": "Secretaria", "password": PASSWORD, "role": "secretaria"})
    sec = TestClient(app)
    login(sec, "s@a.cl")
    r = sec.post("/api/v1/assistant/chat", json={"message": f"cronologia de la causa {case_id}"})
    assert r.status_code == 404
    assert ask(sec, "cuantas causas tengo")["answer"].startswith("Tienes 0")


def test_tool_calls_are_audited(lawyer):
    ask(lawyer, "muestrame las tareas pendientes")
    actions = [a["action"] for a in lawyer.get("/api/v1/audit").json()]
    assert "assistant.tool_call" in actions


def _llm_with(script):
    """Cliente real de Anthropic con transporte simulado: valida la forma de las peticiones sin llamar a la API."""
    import httpx

    from app.modules.assistant.llm import AnthropicClient

    requests: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        body = json.loads(request.content)
        requests.append({"headers": dict(request.headers), "body": body})
        return httpx.Response(200, json=script(len(requests), body))

    return AnthropicClient(transport=httpx.MockTransport(handler)), requests


@pytest.fixture
def use_llm():
    from app.modules.assistant.llm import get_llm

    def install(client):
        app.dependency_overrides[get_llm] = lambda: client

    yield install
    app.dependency_overrides.pop(get_llm, None)


def test_llm_mode_runs_tools_with_user_permissions_and_cites_sources(lawyer, use_llm, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "anthropic_api_key", "sk-test-not-real")
    new_case(lawyer, materia="civil")

    def script(call, body):
        if call == 1:
            return {"stop_reason": "tool_use", "content": [
                {"type": "tool_use", "id": "tu_1", "name": "count_cases", "input": {"materia": "civil"}}]}
        result = next(b for b in body["messages"][-1]["content"] if b["type"] == "tool_result")
        assert '"count": 1' in result["content"]
        return {"stop_reason": "end_turn", "content": [{"type": "text", "text": "Tienes 1 causa civil."}]}

    client, requests = _llm_with(script)
    use_llm(client)
    reply = ask(lawyer, "cuantas causas civiles tengo")
    assert reply["mode"] == "llm" and reply["answer"] == "Tienes 1 causa civil."
    assert reply["sources"] == [{"type": "cases_query"}] and reply["grounded"] is True
    assert requests[0]["headers"]["x-api-key"] == "sk-test-not-real"
    assert {t["name"] for t in requests[0]["body"]["tools"]} >= {"count_cases", "case_chronology"}


def test_llm_cannot_use_tools_outside_user_permissions_or_see_hidden_cases(lawyer, use_llm):
    case_id = new_case(lawyer, is_restricted=True)
    lawyer.post("/api/v1/users", json={
        "email": "s@a.cl", "full_name": "Secretaria", "password": PASSWORD, "role": "secretaria"})
    sec = TestClient(app)
    login(sec, "s@a.cl")
    seen = {}

    def script(call, body):
        if call == 1:
            return {"stop_reason": "tool_use", "content": [
                {"type": "tool_use", "id": "tu_1", "name": "case_chronology", "input": {"case_id": case_id}},
                {"type": "tool_use", "id": "tu_2", "name": "borrar_todo", "input": {}}]}
        seen["results"] = body["messages"][-1]["content"]
        return {"stop_reason": "end_turn", "content": [{"type": "text", "text": "No tengo acceso a ese expediente."}]}

    client, _ = _llm_with(script)
    use_llm(client)
    reply = ask(sec, "dame la cronologia")
    assert all(r.get("is_error") for r in seen["results"])
    assert "Reservada" not in str(seen["results"]) and reply["grounded"] is False


def test_llm_failure_falls_back_to_rules_and_says_so(lawyer, use_llm):
    import httpx

    from app.modules.assistant.llm import AnthropicClient

    use_llm(AnthropicClient(transport=httpx.MockTransport(lambda r: httpx.Response(500))))
    reply = ask(lawyer, "muestrame las tareas pendientes")
    assert reply["mode"] == "rules" and reply["notice"].startswith("llm_unavailable")


def test_llm_is_disabled_by_default(lawyer):
    from app.modules.assistant.llm import get_llm

    assert get_llm() is None
    assert ask(lawyer, "muestrame las tareas pendientes")["mode"] == "rules"


def test_search_broadens_to_any_word_only_when_exact_match_finds_nothing(lawyer):
    case_id = new_case(lawyer)
    doc_id = upload(lawyer, make_pdf(["Se ordena restituir el inmueble arrendado y pagar las rentas adeudadas."])).json()["id"]
    lawyer.post(f"/api/v1/documents/{doc_id}/approve", json={"case_id": case_id})

    exact = ask(lawyer, "busca inmueble rentas")
    assert exact["answer"].startswith("Coincidencias en documentos aprobados")

    partial = ask(lawyer, "busca inmueble criptomonedas")
    assert partial["answer"].startswith("Coincidencias parciales") and partial["sources"][0]["id"] == doc_id

    none = ask(lawyer, "busca criptomonedas blockchain")
    assert "No encontre evidencia" in none["answer"] and none["sources"] == []


def test_broadened_search_still_respects_permissions(lawyer):
    case_id = new_case(lawyer, is_restricted=True)
    doc_id = upload(lawyer, make_pdf(["Acuerdo reservado sobre la transaccion confidencial."])).json()["id"]
    lawyer.post(f"/api/v1/documents/{doc_id}/approve", json={"case_id": case_id})
    lawyer.post("/api/v1/users", json={
        "email": "s@a.cl", "full_name": "Secretaria", "password": PASSWORD, "role": "secretaria"})
    sec = TestClient(app)
    login(sec, "s@a.cl")
    assert "No encontre evidencia" in ask(sec, "busca transaccion criptomonedas")["answer"]
