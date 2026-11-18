import threading

import pytest

from app.core.config import settings
from app.core.db import system_session
from app.modules.documents.models import Document
from app.modules.documents.service import claim_next, process_queue
from tests.conftest import bootstrap, login
from tests.test_documents import RESOLUCION, make_pdf, upload


@pytest.fixture
def lawyer(client):
    bootstrap(client)
    login(client)
    return client


@pytest.fixture
def queued(monkeypatch):
    # Con PROCESS_INLINE=false la API no procesa: solo el worker lo hace.
    monkeypatch.setattr(settings, "process_inline", False)


def statuses():
    with system_session() as db:
        return [d.status for d in db.query(Document).order_by(Document.id)]


def test_upload_leaves_document_queued_until_a_worker_processes_it(lawyer, queued):
    doc_id = upload(lawyer, make_pdf(RESOLUCION)).json()["id"]
    assert statuses() == ["uploaded"]
    assert process_queue() == 1
    assert statuses() == ["needs_review"]
    assert lawyer.get(f"/api/v1/documents/{doc_id}").json()["extractions"]
    assert process_queue() == 0


def test_new_version_is_also_queued(lawyer, queued):
    doc_id = upload(lawyer, make_pdf(["primera version del escrito"])).json()["id"]
    process_queue()
    r = lawyer.post(f"/api/v1/documents/{doc_id}/versions", files={"file": ("v2.pdf", make_pdf(["segunda version del escrito"]))})
    assert r.status_code == 201 and statuses() == ["uploaded"]
    assert process_queue() == 1 and statuses() == ["needs_review"]


def test_inline_processing_remains_the_default(lawyer):
    upload(lawyer, make_pdf(RESOLUCION))
    assert statuses() == ["needs_review"]


def test_concurrent_workers_never_claim_the_same_document(lawyer, queued):
    total = 9
    for i in range(total):
        assert upload(lawyer, make_pdf([f"documento numero {i} con contenido propio"])).status_code == 201

    claimed: list[int] = []
    lock = threading.Lock()

    def worker():
        while (document_id := claim_next()) is not None:
            with lock:
                claimed.append(document_id)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(claimed) == list(range(1, total + 1))
    assert len(set(claimed)) == total
    assert set(statuses()) == {"processing"}


class Boom(Exception):
    pass


@pytest.fixture
def broken_processing(monkeypatch):
    from app.modules.documents import service

    state = {"fail": True, "calls": 0}
    original = service._process

    def flaky(db, doc):
        state["calls"] += 1
        if state["fail"]:
            raise Boom("simulado")
        return original(db, doc)

    monkeypatch.setattr(service, "_process", flaky)
    return state


def doc_row():
    with system_session() as db:
        d = db.query(Document).one()
        return d.status, d.attempts, d.retry_at, d.status_detail


def test_failed_processing_is_retried_with_growing_delay(lawyer, queued, broken_processing, monkeypatch):
    from datetime import timedelta

    from app.core.db import utcnow

    monkeypatch.setattr(settings, "retry_base_seconds", 30)
    monkeypatch.setattr(settings, "max_processing_attempts", 3)
    upload(lawyer, make_pdf(RESOLUCION))
    delays = []
    for attempt in (1, 2, 3):
        with system_session() as db:
            db.query(Document).update({"retry_at": None})
            db.commit()
        process_queue()
        status, attempts, retry_at, detail = doc_row()
        if attempt < 3:
            assert status == "uploaded" and attempts == attempt and f"{attempt}/2" in detail
            delays.append(round((retry_at - utcnow()).total_seconds() / 10) * 10)
    assert delays == [30, 60]
    assert status == "failed" and attempts == 3 and "fallo definitivo" in detail and retry_at is None


def test_documents_waiting_for_retry_are_not_claimed_early(lawyer, queued, broken_processing):
    upload(lawyer, make_pdf(RESOLUCION))
    assert process_queue() == 1
    broken_processing["fail"] = False
    assert process_queue() == 0 and broken_processing["calls"] == 1
    with system_session() as db:
        from app.core.db import utcnow
        from datetime import timedelta

        db.query(Document).update({"retry_at": utcnow() - timedelta(seconds=1)})
        db.commit()
    assert process_queue() == 1
    status, attempts, retry_at, _ = doc_row()
    assert status == "needs_review" and retry_at is None


def test_manual_retry_resets_a_failed_document(lawyer, queued, broken_processing, monkeypatch):
    monkeypatch.setattr(settings, "max_processing_attempts", 1)
    doc_id = upload(lawyer, make_pdf(RESOLUCION)).json()["id"]
    process_queue()
    assert doc_row()[0] == "failed"
    assert lawyer.post(f"/api/v1/documents/{doc_id}/retry").status_code == 200
    assert doc_row()[:2] == ("uploaded", 0)
    broken_processing["fail"] = False
    process_queue()
    assert doc_row()[0] == "needs_review"
    assert lawyer.post(f"/api/v1/documents/{doc_id}/retry").status_code == 409
    assert "document.retry_requested" in [a["action"] for a in lawyer.get("/api/v1/audit").json()]
