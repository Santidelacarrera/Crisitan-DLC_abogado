import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.rut import normalize_rut
from app.main import app
from tests.conftest import PASSWORD, bootstrap, limit_secretary_to_case_access, login


def secretary(client: TestClient) -> TestClient:
    client.post("/api/v1/users", json={
        "email": "s@a.cl", "full_name": "Secretaria", "password": PASSWORD, "role": "secretaria"})
    sec = TestClient(app)
    assert login(sec, "s@a.cl").status_code == 200
    return sec


@pytest.fixture
def lawyer(client):
    bootstrap(client)
    login(client)
    return client


def make_client(c: TestClient, name="Cliente Uno", rut=None):
    r = c.post("/api/v1/clients", json={"name": name, "rut": rut})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_rut_validation():
    assert normalize_rut("12.345.678-5") == "12345678-5"
    assert normalize_rut("11.111.111-1") == "11111111-1"
    with pytest.raises(ValueError):
        normalize_rut("12.345.678-9")


def test_client_rut_normalized_and_unique(lawyer):
    r = lawyer.post("/api/v1/clients", json={"name": "Cliente Uno", "rut": "12.345.678-5"})
    assert r.json()["rut"] == "12345678-5"
    dup = lawyer.post("/api/v1/clients", json={"name": "Otro", "rut": "12345678-5"})
    assert dup.status_code == 409
    bad = lawyer.post("/api/v1/clients", json={"name": "Malo", "rut": "12345678-9"})
    assert bad.status_code == 422


def test_case_flexible_identifiers_and_filters(lawyer):
    cid = make_client(lawyer)
    lawyer.post("/api/v1/cases", json={"name": "Causa civil", "client_id": cid, "materia": "civil", "rol": "C-1234-2025"})
    lawyer.post("/api/v1/cases", json={"name": "Causa penal", "client_id": cid, "materia": "penal", "rit": "O-55-2025", "ruc": "2500012345-6"})
    res = lawyer.get("/api/v1/cases", params={"materia": "penal"}).json()
    assert res["total"] == 1 and res["items"][0]["ruc"] == "2500012345-6"
    assert lawyer.get("/api/v1/cases", params={"q": "C-1234-2025"}).json()["total"] == 1


def test_secretary_creates_and_sets_states_like_lawyer(lawyer):
    cid = make_client(lawyer)
    sec = secretary(lawyer)
    r = sec.post("/api/v1/cases", json={"name": "Activa", "client_id": cid, "admin_state": "active", "strategic_state": "prioritaria"})
    assert r.status_code == 201
    body = r.json()
    assert body["admin_state"] == "active" and body["strategic_state"] == "prioritaria"
    assert sec.patch(f"/api/v1/cases/{body['id']}", json={"strategic_state": "prioritaria"}).status_code == 200
    assert sec.patch(f"/api/v1/cases/{body['id']}", json={"description": "ok"}).status_code == 200


def test_secretary_can_edit_active_case(lawyer):
    cid = make_client(lawyer)
    sec = secretary(lawyer)
    case = lawyer.post("/api/v1/cases", json={"name": "Activa", "client_id": cid, "admin_state": "active"}).json()
    assert sec.patch(f"/api/v1/cases/{case['id']}", json={"description": "x"}).status_code == 200


def test_restricted_case_hidden_until_access_granted(lawyer):
    limit_secretary_to_case_access()
    cid = make_client(lawyer)
    sec = secretary(lawyer)
    case = lawyer.post("/api/v1/cases", json={"name": "Reservada", "client_id": cid, "is_restricted": True}).json()
    assert sec.get(f"/api/v1/cases/{case['id']}").status_code == 404
    assert sec.get("/api/v1/cases").json()["total"] == 0
    sec_id = lawyer.get("/api/v1/users").json()[1]["id"]
    assert lawyer.post(f"/api/v1/cases/{case['id']}/access", params={"user_id": sec_id}).status_code == 204
    assert sec.get(f"/api/v1/cases/{case['id']}").status_code == 200


def test_private_notes_shared_with_secretary(lawyer):
    cid = make_client(lawyer)
    sec = secretary(lawyer)
    case = lawyer.post("/api/v1/cases", json={"name": "Caso C", "client_id": cid}).json()
    assert lawyer.post(f"/api/v1/cases/{case['id']}/notes", json={"body": "estrategia"}).status_code == 201
    assert sec.get(f"/api/v1/cases/{case['id']}/notes").status_code == 200
    assert sec.post(f"/api/v1/cases/{case['id']}/notes", json={"body": "x"}).status_code == 201


def test_cross_org_isolation(lawyer, monkeypatch):
    monkeypatch.setattr(settings, "allow_org_signup", True)
    cid = make_client(lawyer)
    case = lawyer.post("/api/v1/cases", json={"name": "Caso A", "client_id": cid}).json()

    other = TestClient(app)
    bootstrap(other, org="Estudio B", email="b@b.cl")
    login(other, "b@b.cl")
    assert other.get(f"/api/v1/cases/{case['id']}").status_code == 404
    assert other.get(f"/api/v1/clients/{cid}").status_code == 404
    assert other.get("/api/v1/cases").json()["total"] == 0
    r = other.post("/api/v1/cases", json={"name": "Robo", "client_id": cid})
    assert r.status_code == 422


def test_case_history_records_changes(lawyer):
    cid = make_client(lawyer)
    case = lawyer.post("/api/v1/cases", json={"name": "Caso H", "client_id": cid}).json()
    lawyer.patch(f"/api/v1/cases/{case['id']}", json={"procedural_state": "en_tramitacion"})
    history = lawyer.get(f"/api/v1/cases/{case['id']}/history").json()
    assert history[0]["detail"]["changes"]["procedural_state"] == [None, "en_tramitacion"]


def test_dashboard_counts_real_data(lawyer):
    cid = make_client(lawyer)
    lawyer.post("/api/v1/cases", json={"name": "Caso A", "client_id": cid, "admin_state": "active", "materia": "civil"})
    lawyer.post("/api/v1/cases", json={"name": "Caso B", "client_id": cid})
    d = lawyer.get("/api/v1/dashboard").json()
    assert d["total_cases"] == 2
    assert d["cases_by_admin_state"] == {"active": 1, "draft": 1}


def test_parties_listing(lawyer):
    cid = make_client(lawyer)
    case_id = lawyer.post("/api/v1/cases", json={"name": "Caso con partes", "client_id": cid}).json()["id"]
    cp = lawyer.post("/api/v1/counterparties", json={"name": "Contraparte SA", "rut": "11.111.111-1"}).json()["id"]
    assert lawyer.post(f"/api/v1/cases/{case_id}/parties", json={"counterparty_id": cp, "role": "demandado"}).status_code == 201
    parties = lawyer.get(f"/api/v1/cases/{case_id}/parties").json()
    assert parties[0]["name"] == "Contraparte SA" and parties[0]["role"] == "demandado" and parties[0]["rut"] == "11111111-1"


def test_access_listing_and_revocation(lawyer):
    limit_secretary_to_case_access()
    cid = make_client(lawyer)
    sec = secretary(lawyer)
    case_id = lawyer.post("/api/v1/cases", json={"name": "Reservada", "client_id": cid, "is_restricted": True}).json()["id"]
    sec_id = lawyer.get("/api/v1/users").json()[1]["id"]
    lawyer.post(f"/api/v1/cases/{case_id}/access", params={"user_id": sec_id})
    assert [a["user_id"] for a in lawyer.get(f"/api/v1/cases/{case_id}/access").json()] == [sec_id]
    assert sec.get(f"/api/v1/cases/{case_id}").status_code == 200
    assert sec.get(f"/api/v1/cases/{case_id}/access").status_code == 403
    assert lawyer.delete(f"/api/v1/cases/{case_id}/access/{sec_id}").status_code == 204
    assert sec.get(f"/api/v1/cases/{case_id}").status_code == 404
    assert lawyer.get(f"/api/v1/cases/{case_id}/access").json() == []


def test_client_export_for_access_requests(lawyer):
    cid = make_client(lawyer, rut="11.111.111-1")
    other = make_client(lawyer, name="Otro Cliente")
    case = lawyer.post("/api/v1/cases", json={"name": "Caso Export", "client_id": cid, "rol": "C-9-2026"}).json()
    lawyer.post("/api/v1/cases", json={"name": "Caso Ajeno", "client_id": other})
    lawyer.post(f"/api/v1/cases/{case['id']}/notes", json={"body": "estrategia reservada"})

    export = lawyer.get(f"/api/v1/clients/{cid}/export")
    assert export.status_code == 200
    data = export.json()
    assert data["client"]["rut"] == "11111111-1" and "organization_id" not in data["client"]
    assert [c["name"] for c in data["cases"]] == ["Caso Export"]
    assert "estrategia reservada" not in export.text and data["excluded"]
    assert lawyer.get("/api/v1/audit", params={"entity": "client"}).text.count("client.exported") == 1
    assert secretary(lawyer).get(f"/api/v1/clients/{cid}/export").status_code == 200
