import inspect

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.modules.judicial import providers, router as judicial_router
from tests.conftest import PASSWORD, bootstrap, login
from tests.test_documents import new_case


@pytest.fixture
def lawyer(client):
    bootstrap(client)
    login(client)
    return client


def observation(state="En tramitacion", movements=None):
    return {
        "observed_at": "2026-11-18T10:00:00Z", "state": state, "caratula": "PEREZ / GONZALEZ",
        "source_ref": "OJV consulta unificada",
        "movements": movements if movements is not None else [
            {"occurred_on": "2026-11-10", "description": "Resolucion: se tiene por contestada la demanda"}],
    }


def test_import_marks_data_as_manual_not_official(lawyer):
    case_id = new_case(lawyer, rol="C-1234-2025")
    r = lawyer.post(f"/api/v1/judicial/cases/{case_id}/imports", json=observation())
    assert r.status_code == 201
    body = r.json()
    assert body["source_kind"] == "manual" and body["official"] is False
    assert body["first_observation"] is True and len(body["new_movements"]) == 1
    assert lawyer.get(f"/api/v1/judicial/cases/{case_id}/movements").json()[0]["source_kind"] == "manual"
    assert lawyer.get("/api/v1/judicial/queries").json()[0]["identifier"] == "C-1234-2025"


def test_novelties_detected_and_notified(lawyer):
    case_id = new_case(lawyer)
    lawyer.post(f"/api/v1/judicial/cases/{case_id}/imports", json=observation())
    nothing = lawyer.post(f"/api/v1/judicial/cases/{case_id}/imports", json=observation()).json()
    assert nothing["new_movements"] == [] and nothing["state_changed"] is False

    lawyer.get("/api/v1/notifications")
    news = observation(state="Suspendida", movements=[
        {"occurred_on": "2026-11-10", "description": "Resolucion:  se tiene por contestada la demanda"},
        {"occurred_on": "2026-11-17", "description": "Se cita a audiencia"}])
    r = lawyer.post(f"/api/v1/judicial/cases/{case_id}/imports", json=news).json()
    assert [m["description"] for m in r["new_movements"]] == ["Se cita a audiencia"]
    assert r["state_changed"] is True and r["previous_state"] == "En tramitacion"
    kinds = [n["kind"] for n in lawyer.get("/api/v1/notifications").json()]
    assert "judicial_news" in kinds


def test_comparison_reports_differences_without_changing_case(lawyer):
    case_id = new_case(lawyer)
    lawyer.patch(f"/api/v1/cases/{case_id}", json={"procedural_state": "En tramitacion"})
    lawyer.post(f"/api/v1/judicial/cases/{case_id}/imports", json=observation(state="Terminada"))
    cmp = lawyer.get(f"/api/v1/judicial/cases/{case_id}/comparison").json()
    assert cmp["state"]["differs"] is True and cmp["source_kind"] == "manual"
    assert len(cmp["movements_missing_internally"]) == 1
    assert lawyer.get(f"/api/v1/cases/{case_id}").json()["procedural_state"] == "En tramitacion"


def test_secretary_uses_judicial_module_like_lawyer(lawyer):
    lawyer.post("/api/v1/users", json={
        "email": "s@a.cl", "full_name": "Secretaria", "password": PASSWORD, "role": "secretaria"})
    sec = TestClient(app)
    login(sec, "s@a.cl")
    case_id = new_case(lawyer)
    assert sec.post(f"/api/v1/judicial/cases/{case_id}/imports", json=observation()).status_code == lawyer.post(
        f"/api/v1/judicial/cases/{case_id}/imports", json=observation()).status_code
    assert sec.get("/api/v1/judicial/queries").status_code == lawyer.get("/api/v1/judicial/queries").status_code


def test_automatic_sources_are_reported_unavailable(lawyer):
    status = lawyer.get("/api/v1/judicial/providers").json()
    assert status["manual_import"]["available"] is True
    assert status["official_api"]["available"] is False and status["third_party"]["available"] is False


def test_connector_is_read_only_by_construction():
    public = {n for n, _ in inspect.getmembers(providers.JudicialProvider) if not n.startswith("_")}
    assert not {"submit", "file", "send", "update", "delete", "pay", "sign"} & public
    source = inspect.getsource(judicial_router)
    assert "httpx" not in source and "requests" not in source and "playwright" not in source
