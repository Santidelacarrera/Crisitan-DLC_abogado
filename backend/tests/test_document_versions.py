import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import app
from tests.conftest import BACKEND_ROOT, PASSWORD, admin_engine, bootstrap, login
from tests.test_documents import RESOLUCION, fields, make_pdf, new_case, upload


@pytest.fixture
def lawyer(client):
    bootstrap(client)
    login(client)
    return client


@pytest.fixture
def secretary(lawyer):
    lawyer.post("/api/v1/users", json={
        "email": "s@a.cl", "full_name": "Secretaria", "password": PASSWORD, "role": "secretaria"})
    sec = TestClient(app)
    login(sec, "s@a.cl")
    return sec


NEW_TEXT = ["Santiago, 3 de julio de 2025\nROL: C-9999-2025"]


def add_version(c, doc_id, data, name="v2.pdf"):
    return c.post(f"/api/v1/documents/{doc_id}/versions", files={"file": (name, data)})


def test_first_upload_creates_version_one(lawyer):
    doc_id = upload(lawyer, make_pdf(RESOLUCION)).json()["id"]
    versions = lawyer.get(f"/api/v1/documents/{doc_id}/versions").json()
    assert [v["number"] for v in versions] == [1]
    assert lawyer.get(f"/api/v1/documents/{doc_id}").json()["version"] == 1


def test_new_version_replaces_content_resets_review_and_keeps_history(lawyer):
    case_id = new_case(lawyer)
    original = make_pdf(RESOLUCION)
    doc_id = upload(lawyer, original).json()["id"]
    rol = fields(lawyer, doc_id)["rol"]
    lawyer.post(f"/api/v1/documents/{doc_id}/extractions/{rol['id']}/confirm")

    r = add_version(lawyer, doc_id, make_pdf(NEW_TEXT))
    assert r.status_code == 201 and r.json()["version"] == 2
    doc = lawyer.get(f"/api/v1/documents/{doc_id}").json()
    ex = {e["field"]: e for e in doc["extractions"]}
    assert doc["version"] == 2 and doc["status"] == "needs_review"
    assert ex["rol"]["value"] == "C-9999-2025" and ex["rol"]["status"] == "proposed"
    assert lawyer.get(f"/api/v1/documents/{doc_id}/file").content != original
    assert lawyer.get(f"/api/v1/documents/{doc_id}/file", params={"version": 1}).content == original
    assert lawyer.get(f"/api/v1/documents/{doc_id}/file", params={"version": 9}).status_code == 404
    assert [v["number"] for v in lawyer.get(f"/api/v1/documents/{doc_id}/versions").json()] == [2, 1]
    detail = [a for a in lawyer.get("/api/v1/audit").json() if a["action"] == "document.version_added"][0]["detail"]
    assert detail["confirmed_extractions_discarded"] == 1 and case_id


def test_replacing_an_approved_document_removes_it_from_search_until_reapproved(lawyer):
    case_id = new_case(lawyer)
    doc_id = upload(lawyer, make_pdf(["La demandada debe restituir el inmueble arrendado."])).json()["id"]
    lawyer.post(f"/api/v1/documents/{doc_id}/approve", json={"case_id": case_id})
    assert lawyer.get("/api/v1/search", params={"q": "inmueble"}).json()
    add_version(lawyer, doc_id, make_pdf(["Texto completamente distinto sobre otra materia laboral."]))
    assert lawyer.get("/api/v1/search", params={"q": "inmueble"}).json() == []
    assert lawyer.get("/api/v1/search", params={"q": "laboral"}).json() == []
    lawyer.post(f"/api/v1/documents/{doc_id}/approve", json={"case_id": case_id})
    assert lawyer.get("/api/v1/search", params={"q": "laboral"}).json()
    assert lawyer.get("/api/v1/search", params={"q": "inmueble"}).json() == []


def test_duplicate_content_is_rejected_across_documents_and_versions(lawyer):
    a = make_pdf(["contenido A distinto"])
    b = make_pdf(["contenido B distinto"])
    doc_a = upload(lawyer, a).json()["id"]
    upload(lawyer, b)
    assert add_version(lawyer, doc_a, b).status_code == 409
    assert add_version(lawyer, doc_a, make_pdf(["contenido C nuevo"])).status_code == 201
    assert upload(lawyer, a).status_code == 409


def test_secretary_can_version_approved_documents_like_lawyer(lawyer, secretary):
    case_id = new_case(lawyer)
    doc_id = upload(secretary, make_pdf(["borrador inicial del escrito"])).json()["id"]
    assert add_version(secretary, doc_id, make_pdf(["borrador corregido del escrito"])).status_code == 201
    lawyer.post(f"/api/v1/documents/{doc_id}/approve", json={"case_id": case_id})
    assert add_version(secretary, doc_id, make_pdf(["cambio de la secretaria sobre lo aprobado"])).status_code == 201
    assert add_version(lawyer, doc_id, make_pdf(["version del abogado sobre lo aprobado"])).status_code == 201


def test_versions_are_isolated_between_organizations(lawyer, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "allow_org_signup", True)
    doc_id = upload(lawyer, make_pdf(["documento de la organizacion A"])).json()["id"]
    other = TestClient(app)
    bootstrap(other, org="Estudio B", email="b@b.cl")
    login(other, "b@b.cl")
    assert other.get(f"/api/v1/documents/{doc_id}/versions").status_code == 404
    assert add_version(other, doc_id, make_pdf(["intento ajeno"])).status_code == 404
    assert upload(other, make_pdf(["documento de la organizacion A"])).status_code == 201


def test_migration_backfills_version_one_for_existing_documents(lawyer):
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    doc_id = upload(lawyer, make_pdf(RESOLUCION)).json()["id"]
    try:
        command.downgrade(config, "0009")
        with admin_engine.connect() as conn:
            assert conn.execute(text("select to_regclass('document_versions')")).scalar() is None
        command.upgrade(config, "0010")
        with admin_engine.connect() as conn:
            rows = conn.execute(text("select document_id, number from document_versions")).all()
        assert rows == [(doc_id, 1)]
    finally:
        command.upgrade(config, "head")
