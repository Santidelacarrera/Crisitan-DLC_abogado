import os
import socket
import socketserver
import struct
import threading

import pytest

from app.core.config import settings
from app.core.db import system_session
from app.modules.documents import antivirus
from app.modules.documents.models import Document
from app.modules.documents.storage import storage
from tests.conftest import bootstrap, login
from tests.test_documents import RESOLUCION, make_pdf, upload

MARKER = b"VIRUS-DE-PRUEBA"
RECEIVED: list[int] = []


class FakeClamd(socketserver.BaseRequestHandler):
    """Implementa lo minimo del protocolo INSTREAM de clamd para probar el cliente sin descargar firmas."""

    def handle(self):
        conn = self.request
        assert self._read(conn, 10) == b"zINSTREAM\0"
        payload = b""
        while (size := struct.unpack("!I", self._read(conn, 4))[0]) > 0:
            payload += self._read(conn, size)
        RECEIVED.append(len(payload))
        conn.sendall(b"stream: Test.Signature FOUND\0" if MARKER in payload else b"stream: OK\0")

    @staticmethod
    def _read(conn, n):
        data = b""
        while len(data) < n:
            data += conn.recv(n - len(data))
        return data


@pytest.fixture
def fake_clamd(monkeypatch):
    RECEIVED.clear()
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), FakeClamd)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(settings, "clamav_host", "127.0.0.1")
    monkeypatch.setattr(settings, "clamav_port", server.server_address[1])
    yield
    server.shutdown()
    server.server_close()


@pytest.fixture
def lawyer(client):
    bootstrap(client)
    login(client)
    return client


def stored_documents() -> int:
    with system_session() as db:
        return db.query(Document).count()


def test_clean_upload_passes_through_the_scanner(lawyer, fake_clamd):
    r = upload(lawyer, make_pdf(RESOLUCION))
    assert r.status_code == 201 and RECEIVED and stored_documents() == 1


def test_infected_upload_is_rejected_audited_and_not_stored(lawyer, fake_clamd):
    r = upload(lawyer, MARKER + b" contenido de texto plano")
    assert r.status_code == 422 and r.json()["detail"] == "malware_detected"
    assert stored_documents() == 0 and storage.keys() == []
    entry = next(a for a in lawyer.get("/api/v1/audit").json() if a["action"] == "document.rejected_malware")
    assert entry["detail"]["signature"] == "Test.Signature" and len(entry["detail"]["sha256"]) == 64


def test_infected_new_version_is_rejected_and_current_content_is_kept(lawyer, fake_clamd):
    doc_id = upload(lawyer, make_pdf(["version limpia del escrito"])).json()["id"]
    bad = lawyer.post(f"/api/v1/documents/{doc_id}/versions", files={"file": ("v2.txt", MARKER + b" otra cosa")})
    assert bad.status_code == 422
    assert [v["number"] for v in lawyer.get(f"/api/v1/documents/{doc_id}/versions").json()] == [1]


def test_unreachable_scanner_rejects_instead_of_accepting_unchecked(lawyer, monkeypatch):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        free_port = s.getsockname()[1]
    monkeypatch.setattr(settings, "clamav_host", "127.0.0.1")
    monkeypatch.setattr(settings, "clamav_port", free_port)
    r = upload(lawyer, make_pdf(RESOLUCION))
    assert r.status_code == 503 and r.json()["detail"] == "scanner_unavailable"
    assert stored_documents() == 0 and storage.keys() == []


def test_large_files_are_streamed_in_chunks(lawyer, fake_clamd):
    big = b"texto de relleno " * 20000
    assert len(big) > 300_000
    assert upload(lawyer, big, "grande.txt").status_code == 201
    assert RECEIVED[-1] == len(big)


def test_scanning_is_off_when_not_configured(lawyer):
    assert not antivirus.enabled()
    assert upload(lawyer, MARKER + b" sin antivirus configurado").status_code == 201


CLAMAV = os.environ.get("TEST_CLAMAV_HOST", "localhost")


def clamd_ready() -> bool:
    try:
        with socket.create_connection((CLAMAV, 3310), timeout=1) as c:
            c.sendall(b"zPING\0")
            return c.recv(16).startswith(b"PONG")
    except OSError:
        return False


@pytest.mark.skipif(not clamd_ready(), reason="clamd real no disponible (docker run -p 3310:3310 clamav/clamav)")
def test_real_clamd_detects_the_standard_test_signature_and_passes_clean_files(lawyer, monkeypatch):
    monkeypatch.setattr(settings, "clamav_host", CLAMAV)
    # Cadena de prueba estandar de la industria, inofensiva; se arma en tiempo de ejecucion para no activar
    # antivirus locales sobre este archivo de codigo fuente.
    eicar = ("X5O!P%@AP[4\\PZX54(P^)7CC)7}$" + "EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*").encode()
    r = upload(lawyer, eicar, "prueba.txt")
    assert r.status_code == 422 and r.json()["detail"] == "malware_detected"
    entry = next(a for a in lawyer.get("/api/v1/audit").json() if a["action"] == "document.rejected_malware")
    assert "Eicar" in entry["detail"]["signature"]
    assert upload(lawyer, make_pdf(RESOLUCION)).status_code == 201
