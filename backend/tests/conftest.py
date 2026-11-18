import os

os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://orbit:orbit_dev@localhost:5433/orbit_test"
)
os.environ.setdefault("SECRET_KEY", "test-secret-key-with-at-least-32-bytes!!")
os.environ["COOKIE_SECURE"] = "false"
os.environ.setdefault("FILE_KEY", "MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE=")
os.environ["STORAGE_DIR"] = "storage_test"

import pytest
from fastapi.testclient import TestClient

from app.core.db import Base, engine
from app.core.mail import get_mailer
from app.main import app
from app.modules.audit import models as _a  # noqa: F401
from app.modules.calendar import models as _cal  # noqa: F401
from app.modules.documents import models as _d  # noqa: F401
from app.modules.cases import models as _c  # noqa: F401
from app.modules.clients import models as _cl  # noqa: F401
from app.modules.judicial import models as _j  # noqa: F401
from app.modules.identity import models as _i  # noqa: F401

PASSWORD = "clave-segura-123"


@pytest.fixture(autouse=True)
def clean_db():
    from app.core import ratelimit

    ratelimit.reset()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


@pytest.fixture
def client():
    return TestClient(app)


def bootstrap(client: TestClient, org="Estudio A", email="abogado@a.cl"):
    r = client.post("/api/v1/auth/bootstrap", json={
        "organization_name": org, "email": email, "full_name": "Abogado Uno", "password": PASSWORD,
    })
    assert r.status_code == 201, r.text


def login(client: TestClient, email="abogado@a.cl", password=PASSWORD):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    if r.status_code == 200:
        client.headers["x-csrf-token"] = client.cookies["orbit_csrf"]
    return r


class OutboxMailer:
    """Doble de prueba: guarda los mensajes en memoria en lugar de enviarlos por SMTP."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    def send(self, to: str, subject: str, body: str) -> None:
        self.sent.append((to, subject, body))


@pytest.fixture
def outbox():
    box = OutboxMailer()
    app.dependency_overrides[get_mailer] = lambda: box
    yield box
    app.dependency_overrides.pop(get_mailer, None)
