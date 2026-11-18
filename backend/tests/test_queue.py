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
