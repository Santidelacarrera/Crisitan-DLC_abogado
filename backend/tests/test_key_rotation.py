import time

import pytest
from cryptography.fernet import Fernet, InvalidToken
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.modules.documents.storage import storage
from scripts.rotate_file_key import rotate
from tests.conftest import PASSWORD, bootstrap, login
from tests.test_documents import RESOLUCION, make_pdf, upload

OLD_KEY = "MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE="


@pytest.fixture
def lawyer(client):
    bootstrap(client)
    login(client)
    return client


@pytest.fixture
def new_key():
    return Fernet.generate_key().decode()


def start_rotation(monkeypatch, new_key):
    monkeypatch.setattr(settings, "file_key", new_key)
    monkeypatch.setattr(settings, "file_key_previous", OLD_KEY)


def test_files_and_mfa_secret_keep_working_during_rotation_before_running_the_script(lawyer, monkeypatch, new_key):
    pdf = make_pdf(RESOLUCION)
    doc_id = upload(lawyer, pdf).json()["id"]
    start_rotation(monkeypatch, new_key)
    assert lawyer.get(f"/api/v1/documents/{doc_id}/file").content == pdf


def test_rotation_reencrypts_everything_so_the_old_key_is_no_longer_needed(lawyer, monkeypatch, new_key):
    import pyotp

    pdf = make_pdf(RESOLUCION)
    doc_id = upload(lawyer, pdf).json()["id"]
    secret = lawyer.post("/api/v1/auth/mfa/setup").json()["secret"]
    lawyer.post("/api/v1/auth/mfa/enable", json={"code": pyotp.TOTP(secret).now()})

    start_rotation(monkeypatch, new_key)
    dry = rotate(dry_run=True)
    assert dry["files_rotated"] == 1 and dry["mfa_rotated"] == 1
    assert rotate(dry_run=True) == dry

    stats = rotate()
    assert stats == {"files_rotated": 1, "files_current": 0, "mfa_rotated": 1, "mfa_current": 0, "whatsapp_rotated": 0,
                     "whatsapp_current": 0, "unreadable": 0}
    assert rotate() == {"files_rotated": 0, "files_current": 1, "mfa_rotated": 0, "mfa_current": 1, "whatsapp_rotated": 0,
                        "whatsapp_current": 0, "unreadable": 0}

    monkeypatch.setattr(settings, "file_key_previous", None)
    assert lawyer.get(f"/api/v1/documents/{doc_id}/file").content == pdf
    code = pyotp.TOTP(secret).at(time.time() + 30)
    ok = TestClient(app).post("/api/v1/auth/login", json={"email": "abogado@a.cl", "password": PASSWORD, "code": code})
    assert ok.status_code == 200


def test_old_key_alone_cannot_open_rotated_files(lawyer, monkeypatch, new_key):
    upload(lawyer, make_pdf(RESOLUCION))
    start_rotation(monkeypatch, new_key)
    rotate()
    token = storage.raw(storage.keys()[0])
    with pytest.raises(InvalidToken):
        Fernet(OLD_KEY.encode()).decrypt(token)
    Fernet(new_key.encode()).decrypt(token)


def test_unreadable_items_are_reported_and_not_touched(lawyer, monkeypatch, new_key):
    upload(lawyer, make_pdf(RESOLUCION))
    key = storage.keys()[0]
    before = storage.raw(key)
    # La clave anterior no esta configurada: el script no puede abrir el archivo y debe avisar sin modificarlo.
    monkeypatch.setattr(settings, "file_key", new_key)
    monkeypatch.setattr(settings, "file_key_previous", None)
    stats = rotate()
    assert stats["unreadable"] == 1 and stats["files_rotated"] == 0
    assert storage.raw(key) == before


def test_rotation_leaves_no_temporary_files(lawyer, monkeypatch, new_key):
    upload(lawyer, make_pdf(RESOLUCION))
    start_rotation(monkeypatch, new_key)
    rotate()
    assert not [k for k in storage.keys() if k.endswith(".rotating")]


def test_settings_reject_invalid_previous_keys():
    from pydantic import ValidationError

    from app.core.config import Settings

    with pytest.raises(ValidationError):
        Settings(secret_key="x" * 40, file_key=OLD_KEY, file_key_previous="no-es-una-clave")
    assert Settings(secret_key="x" * 40, file_key=OLD_KEY, file_key_previous=f"{OLD_KEY}, {Fernet.generate_key().decode()}").previous_file_keys
