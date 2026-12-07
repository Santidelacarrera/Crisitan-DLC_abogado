import pathlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import settings
from app.main import app
from tests.conftest import PASSWORD, admin_engine, bootstrap, login
from tests.test_documents import RESOLUCION, make_pdf, upload


@pytest.fixture
def lawyer(client):
    bootstrap(client)
    login(client)
    return client


def stored_files() -> set[pathlib.Path]:
    return {p for p in pathlib.Path(settings.storage_dir).rglob("*") if p.is_file()}


def count(table: str) -> int:
    with admin_engine.connect() as conn:
        return conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


def case_with_everything(c: TestClient, client_id: int, name: str, pdf_pages: list[str]) -> tuple[int, int]:
    case_id = c.post("/api/v1/cases", json={"name": name, "client_id": client_id}).json()["id"]
    doc_id = upload(c, make_pdf(pdf_pages), name=f"{name}.pdf").json()["id"]
    assert c.post(f"/api/v1/documents/{doc_id}/approve", json={"case_id": case_id}).status_code == 200
    c.post(f"/api/v1/documents/{doc_id}/versions", files={"file": (f"{name}-v2.pdf", make_pdf(pdf_pages + ["anexo"]))})
    c.post(f"/api/v1/cases/{case_id}/notes", json={"body": "estrategia reservada"})
    c.post("/api/v1/events", json={"kind": "audiencia", "title": f"Audiencia {name}", "case_id": case_id,
                                   "starts_at": "2030-05-20T10:00:00-04:00"})
    c.post("/api/v1/tasks", json={"title": f"Preparar {name}", "case_id": case_id})
    return case_id, doc_id


def test_erase_client_removes_cases_documents_files_and_keeps_audit_without_names(lawyer):
    cid = lawyer.post("/api/v1/clients", json={"name": "Cliente Borrable"}).json()["id"]
    other = lawyer.post("/api/v1/clients", json={"name": "Cliente Que Queda"}).json()["id"]
    case_with_everything(lawyer, cid, "Caso Borrable", RESOLUCION)
    kept_case, kept_doc = case_with_everything(lawyer, other, "Caso Que Queda", ["Otro escrito, ROL C-77-2025"])
    files_before, versions_before = stored_files(), count("document_versions")

    r = lawyer.post(f"/api/v1/clients/{cid}/erase", json={"confirm": "cliente   borrable"})
    assert r.status_code == 200, r.text
    assert r.json()["erased"] == {"cases": 1, "documents": 1, "events": 1, "tasks": 1}

    assert lawyer.get(f"/api/v1/clients/{cid}").status_code == 404
    assert count("private_notes") == 1 and count("document_versions") == versions_before / 2
    assert lawyer.get(f"/api/v1/cases/{kept_case}").status_code == 200
    assert lawyer.get(f"/api/v1/documents/{kept_doc}/file").status_code == 200
    gone = files_before - stored_files()
    assert len(gone) == 2 and stored_files()
    log = lawyer.get("/api/v1/audit", params={"entity": "client"}).text
    assert "client.erased" in log and "Borrable" not in log


def test_erase_requires_typed_name(lawyer):
    cid = lawyer.post("/api/v1/clients", json={"name": "Cliente Uno"}).json()["id"]
    r = lawyer.post(f"/api/v1/clients/{cid}/erase", json={"confirm": "Cliente Dos"})
    assert r.status_code == 422 and r.json()["detail"] == "confirmation_mismatch"
    assert lawyer.get(f"/api/v1/clients/{cid}").status_code == 200


def test_erase_case_keeps_client_and_other_cases(lawyer):
    cid = lawyer.post("/api/v1/clients", json={"name": "Cliente"}).json()["id"]
    gone, gone_doc = case_with_everything(lawyer, cid, "Caso Uno", RESOLUCION)
    kept, _ = case_with_everything(lawyer, cid, "Caso Dos", ["Escrito distinto, ROL C-88-2025"])
    r = lawyer.post(f"/api/v1/cases/{gone}/erase", json={"confirm": "Caso Uno"})
    assert r.status_code == 200 and r.json()["erased"]["documents"] == 1
    assert lawyer.get(f"/api/v1/cases/{gone}").status_code == 404
    assert lawyer.get(f"/api/v1/documents/{gone_doc}").status_code == 404
    assert lawyer.get(f"/api/v1/clients/{cid}").status_code == 200
    events = lawyer.get("/api/v1/events", params={"start": "2030-01-01T00:00:00-03:00",
                                                   "end": "2031-01-01T00:00:00-03:00"}).json()
    assert [e["case_id"] for e in events] == [kept]


def test_erase_document_uploaded_by_mistake(lawyer):
    doc_id = upload(lawyer, make_pdf(RESOLUCION), name="equivocado.pdf").json()["id"]
    assert count("document_chunks") > 0
    r = lawyer.post(f"/api/v1/documents/{doc_id}/erase", json={"confirm": "equivocado.pdf"})
    assert r.status_code == 200
    assert lawyer.get(f"/api/v1/documents/{doc_id}").status_code == 404
    assert count("document_chunks") == 0 and count("document_extractions") == 0 and not stored_files()


def test_erase_is_scoped_to_the_organization(lawyer, monkeypatch):
    monkeypatch.setattr(settings, "allow_org_signup", True)
    cid = lawyer.post("/api/v1/clients", json={"name": "Cliente A"}).json()["id"]
    other = TestClient(app)
    bootstrap(other, org="Estudio B", email="b@b.cl")
    login(other, "b@b.cl")
    assert other.post(f"/api/v1/clients/{cid}/erase", json={"confirm": "Cliente A"}).status_code == 404
    assert lawyer.get(f"/api/v1/clients/{cid}").status_code == 200


def test_secretary_can_erase_like_the_lawyer(lawyer):
    lawyer.post("/api/v1/users", json={
        "email": "s@a.cl", "full_name": "Secretaria", "password": PASSWORD, "role": "secretaria"})
    sec = TestClient(app)
    login(sec, "s@a.cl")
    cid = lawyer.post("/api/v1/clients", json={"name": "Cliente"}).json()["id"]
    assert sec.post(f"/api/v1/clients/{cid}/erase", json={"confirm": "Cliente"}).status_code == 200
