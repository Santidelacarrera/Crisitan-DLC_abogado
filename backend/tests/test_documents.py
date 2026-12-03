import io
import pathlib
import zipfile

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.modules.documents import ocr
from tests.conftest import PASSWORD, bootstrap, limit_secretary_to_case_access, login

RESOLUCION = [
    "Santiago, 12 de marzo de 2025\n1 Juzgado Civil de Santiago\nROL: C-1234-2025\nCaratula: PEREZ / GONZALEZ",
    "Se fija audiencia para el 20 de mayo de 2025.",
]


def make_pdf(pages: list[str]) -> bytes:
    pdf = pymupdf.open()
    for text in pages:
        page = pdf.new_page()
        page.insert_text((72, 72), text)
    return pdf.tobytes()


def make_docx(text: str) -> bytes:
    buf = io.BytesIO()
    body = "".join(f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in text.split("\n"))
    xml = (
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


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


def upload(c, data: bytes, name="doc.pdf"):
    return c.post("/api/v1/documents", files={"file": (name, data)})


def fields(c, doc_id):
    return {e["field"]: e for e in c.get(f"/api/v1/documents/{doc_id}").json()["extractions"]}


def new_case(lawyer, **extra):
    cid = lawyer.post("/api/v1/clients", json={"name": "Cliente"}).json()["id"]
    return lawyer.post("/api/v1/cases", json={"name": "Caso", "client_id": cid, **extra}).json()["id"]


def test_pdf_extraction_keeps_provenance(lawyer):
    r = upload(lawyer, make_pdf(RESOLUCION))
    assert r.status_code == 201
    doc = lawyer.get(f"/api/v1/documents/{r.json()['id']}").json()
    assert doc["status"] == "needs_review" and doc["page_count"] == 2
    ex = {e["field"]: e for e in doc["extractions"]}
    assert ex["rol"]["value"] == "C-1234-2025" and ex["rol"]["page"] == 1
    assert "C-1234-2025" in ex["rol"]["snippet"]
    assert ex["rol"]["status"] == "proposed" and ex["rol"]["confirmed_by_id"] is None
    assert ex["fecha_audiencia"]["value"] == "2025-05-20" and ex["fecha_audiencia"]["page"] == 2
    assert ex["fecha_documento"]["value"] == "2025-03-12"
    assert "Juzgado Civil" in ex["tribunal"]["value"]


def test_docx_supported(lawyer):
    r = upload(lawyer, make_docx("Santiago, 3 de abril de 2025\nRIT: O-55-2025"), "escrito.docx")
    assert fields(lawyer, r.json()["id"])["rit"]["value"] == "O-55-2025"


def test_duplicate_and_bad_files_rejected(lawyer):
    pdf = make_pdf(RESOLUCION)
    assert upload(lawyer, pdf).status_code == 201
    dup = upload(lawyer, pdf)
    assert dup.status_code == 409 and dup.json()["detail"]["error"] == "duplicate"
    assert upload(lawyer, b"\x00\xff\xfe\x00binary").status_code == 415
    assert upload(lawyer, b"PK\x03\x04not really a zip").status_code == 415
    assert upload(lawyer, b"").status_code == 422


def test_scanned_pdf_is_flagged_not_invented(lawyer):
    pdf = pymupdf.open()
    pdf.new_page()
    r = upload(lawyer, pdf.tobytes())
    doc = lawyer.get(f"/api/v1/documents/{r.json()['id']}").json()
    # Con o sin OCR, una pagina sin texto reconocible nunca pasa a revision como si se hubiera leido.
    assert doc["status"] == "needs_ocr" and doc["extractions"] == []
    assert doc["status_detail"].startswith("ocr_sin_resultado" if ocr.available() else "ocr_engine_unavailable")


def test_ambiguity_blocks_approval_until_resolved(lawyer):
    case_id = new_case(lawyer)
    doc_id = upload(lawyer, make_pdf(["ROL: C-1-2025\nROL: C-2-2025"])).json()["id"]
    ex = lawyer.get(f"/api/v1/documents/{doc_id}").json()["extractions"]
    assert {e["status"] for e in ex} == {"ambiguous"}
    assert lawyer.post(f"/api/v1/documents/{doc_id}/approve", json={"case_id": case_id}).status_code == 409
    base = f"/api/v1/documents/{doc_id}/extractions"
    lawyer.post(f"{base}/{ex[0]['id']}/confirm")
    lawyer.post(f"{base}/{ex[1]['id']}/reject")
    assert lawyer.post(f"/api/v1/documents/{doc_id}/approve", json={"case_id": case_id}).status_code == 200


def test_secretary_can_edit_confirm_and_approve_like_lawyer(lawyer, secretary):
    case_id = new_case(lawyer)
    doc_id = upload(secretary, make_pdf(RESOLUCION)).json()["id"]
    ex = fields(secretary, doc_id)["rol"]
    base = f"/api/v1/documents/{doc_id}/extractions/{ex['id']}"
    edited = secretary.patch(base, json={"value": "C-9999-2025"}).json()
    assert edited["method"] == "manual" and edited["status"] == "proposed"
    assert secretary.post(f"{base}/confirm").status_code == 200
    assert secretary.post(f"/api/v1/documents/{doc_id}/approve", json={"case_id": case_id}).status_code == 200


def test_case_suggestion_from_identifiers(lawyer):
    case_id = new_case(lawyer, rol="C-1234-2025")
    doc_id = upload(lawyer, make_pdf(RESOLUCION)).json()["id"]
    assert lawyer.get(f"/api/v1/documents/{doc_id}").json()["suggested_case_id"] == case_id


def test_search_only_returns_approved_documents_and_respects_org(lawyer, monkeypatch):
    monkeypatch.setattr(settings, "allow_org_signup", True)
    case_id = new_case(lawyer)
    doc_id = upload(lawyer, make_pdf(["El demandado debe pagar la indemnizacion por danos."])).json()["id"]
    assert lawyer.get("/api/v1/search", params={"q": "indemnizacion"}).json() == []
    lawyer.post(f"/api/v1/documents/{doc_id}/approve", json={"case_id": case_id})
    hits = lawyer.get("/api/v1/search", params={"q": "indemnizacion"}).json()
    assert hits and hits[0]["document_id"] == doc_id and hits[0]["page"] == 1

    other = TestClient(app)
    bootstrap(other, org="Estudio B", email="b@b.cl")
    login(other, "b@b.cl")
    assert other.get("/api/v1/search", params={"q": "indemnizacion"}).json() == []
    assert other.get(f"/api/v1/documents/{doc_id}").status_code == 404
    assert other.get(f"/api/v1/documents/{doc_id}/file").status_code == 404


def test_restricted_case_documents_hidden_from_secretary(lawyer, secretary):
    limit_secretary_to_case_access()
    case_id = new_case(lawyer, is_restricted=True)
    doc_id = upload(lawyer, make_pdf(["texto cualquiera reservado"])).json()["id"]
    lawyer.post(f"/api/v1/documents/{doc_id}/approve", json={"case_id": case_id})
    assert secretary.get(f"/api/v1/documents/{doc_id}").status_code == 404
    assert secretary.get("/api/v1/search", params={"q": "reservado"}).json() == []


def test_download_roundtrip_and_stored_encrypted(lawyer):
    pdf = make_pdf(RESOLUCION)
    doc_id = upload(lawyer, pdf).json()["id"]
    assert lawyer.get(f"/api/v1/documents/{doc_id}/file").content == pdf
    files = [p for p in pathlib.Path(settings.storage_dir).rglob("*") if p.is_file()]
    assert files and all(not f.read_bytes().startswith(b"%PDF") for f in files)


def test_stuck_documents_are_recovered_without_duplicating_data(lawyer):
    from datetime import timedelta

    from app.core.db import system_session, utcnow
    from app.modules.documents.models import Document, DocumentExtraction
    from app.modules.documents.service import recover_pending

    doc_id = upload(lawyer, make_pdf(RESOLUCION)).json()["id"]
    with system_session() as db:
        doc = db.get(Document, doc_id)
        doc.status, doc.updated_at = "processing", utcnow() - timedelta(minutes=30)
        db.commit()
    assert recover_pending() == 1
    assert recover_pending() == 0
    with system_session() as db:
        rols = db.query(DocumentExtraction).filter_by(document_id=doc_id, field="rol").count()
        assert db.get(Document, doc_id).status == "needs_review" and rols == 1


@pytest.mark.skipif(not ocr.available(), reason="tesseract no esta instalado en este entorno")
def test_ocr_reads_scanned_image_and_marks_lower_confidence(lawyer):
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 100), "ROL: C-4321-2025", fontsize=28)
    page.insert_text((72, 160), "Santiago, 5 de junio de 2025", fontsize=28)
    png = page.get_pixmap(dpi=150).tobytes("png")
    r = upload(lawyer, png, "escaneo.png")
    doc = lawyer.get(f"/api/v1/documents/{r.json()['id']}").json()
    assert doc["status"] == "needs_review" and doc["status_detail"].startswith("ocr_applied")
    rol = next(e for e in doc["extractions"] if e["field"] == "rol")
    assert rol["value"] == "C-4321-2025" and rol["method"] == "ocr" and rol["confidence"] < 0.92


def test_search_snippets_are_plain_text_with_visible_markers_not_html(lawyer):
    case_id = new_case(lawyer)
    doc_id = upload(lawyer, make_pdf(["Se ordena pagar las rentas adeudadas de arriendo."])).json()["id"]
    lawyer.post(f"/api/v1/documents/{doc_id}/approve", json={"case_id": case_id})
    snippet = lawyer.get("/api/v1/search", params={"q": "rentas adeudadas"}).json()[0]["snippet"]
    assert "<b>" not in snippet and "</b>" not in snippet
    assert "\u00abrentas\u00bb" in snippet and "\u00abadeudadas\u00bb" in snippet


def test_chunks_carry_the_section_of_the_writ_and_never_cross_a_heading():
    from app.modules.documents.service import section_chunks

    pages = ["Santiago, 3 de marzo de 2025\nEN LO PRINCIPAL: demanda de cobro.\nSe adeudan $ 5.000.000.\n"
             "PRIMER OTROSI: acompana documentos.\nSe acompana pagare.",
             "Continua el detalle de los documentos acompanados.\nPOR TANTO,\nruego a US. acoger la demanda."]
    chunks = section_chunks(pages)
    assert [(page, section) for page, _, section in chunks] == [
        (1, None), (1, "EN LO PRINCIPAL: demanda de cobro"), (1, "PRIMER OTROSI: acompana documentos"),
        (2, "PRIMER OTROSI: acompana documentos"), (2, "POR TANTO,")]
    assert " ".join(t for _, t, _ in chunks).split() == " ".join(pages).split()


def test_search_hits_include_the_section(client):
    from app.core.db import system_session
    from app.modules.assistant.tools import run_tool
    from app.modules.identity.models import User

    bootstrap(client)
    login(client)
    case_id = new_case(client)
    doc_id = upload(client, make_pdf(["EN LO PRINCIPAL: demanda.\nPRIMER OTROSI: acompana pagare vencido."])).json()["id"]
    client.post(f"/api/v1/documents/{doc_id}/approve", json={"case_id": case_id})
    with system_session() as db:
        hits = run_tool(db, db.query(User).first(), "search_documents", {"query": "pagare vencido"})["hits"]
    assert hits[0]["section"] == "PRIMER OTROSI: acompana pagare vencido"


def test_rechunk_script_adds_sections_to_old_chunks_without_losing_text(client):
    from sqlalchemy import update

    from app.core.db import system_session
    from app.modules.documents.models import DocumentChunk
    from scripts.rechunk_sections import rechunk

    bootstrap(client)
    login(client)
    upload(client, make_pdf(["EN LO PRINCIPAL: demanda.\nPRIMER OTROSI: acompana pagare.", "Pagina dos sin encabezado."]))
    with system_session() as db:
        before = [(c.page, c.text) for c in db.query(DocumentChunk).order_by(DocumentChunk.page, DocumentChunk.id)]
        db.execute(update(DocumentChunk).values(section=None))
        db.commit()
    assert rechunk(dry_run=True) == 1
    assert rechunk() == 1 and rechunk() == 0
    with system_session() as db:
        after = db.query(DocumentChunk).order_by(DocumentChunk.page, DocumentChunk.id).all()
    assert [(c.page, c.text) for c in after] == before
    assert [c.section for c in after] == ["EN LO PRINCIPAL: demanda", "PRIMER OTROSI: acompana pagare", "PRIMER OTROSI: acompana pagare"]
