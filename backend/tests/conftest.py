import os
import shutil
from pathlib import Path

ADMIN_URL = os.environ.get(
    "TEST_ADMIN_DATABASE_URL", "postgresql+psycopg://orbit:orbit_dev@localhost:5433/orbit_test"
)
# La aplicacion se prueba con el rol sin privilegios: asi las politicas RLS se ejercitan de verdad.
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://orbit_app:orbit_app_dev@localhost:5433/orbit_test"
)
os.environ["MIGRATION_DATABASE_URL"] = ADMIN_URL
os.environ.setdefault("SECRET_KEY", "test-secret-key-with-at-least-32-bytes!!")
os.environ["COOKIE_SECURE"] = "false"
os.environ.setdefault("FILE_KEY", "MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE=")
os.environ["STORAGE_DIR"] = "storage_test"
# Las pruebas nunca deben heredar secretos ni proveedores del backend/.env del desarrollador (clave real del LLM, SMTP).
for name in ("LLM_API_KEY", "ANTHROPIC_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "SMTP_HOST", "SMTP_PASSWORD",
             "CLAMAV_HOST", "REDIS_URL", "METRICS_TOKEN", "FILE_KEY_PREVIOUS", "LLM_REASONING_EFFORT",
             "LLM_FALLBACK_BASE_URL", "LLM_FALLBACK_API_KEY", "LLM_FALLBACK_MODEL"):
    os.environ[name] = ""
os.environ["LLM_PROVIDER"] = "anthropic"
os.environ["LLM_ENABLED"] = "false"
os.environ["LLM_MAX_OUTPUT_TOKENS"] = "4096"

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.mail import get_mailer
from app.main import app
from app.modules.assistant import llm as llm_module

# Las pruebas de fallas del proveedor no esperan el reintento por sobrecarga.
llm_module.OVERLOAD_RETRY_SECONDS = 0
PASSWORD = "clave-segura-123"
BACKEND_ROOT = Path(__file__).resolve().parents[1]
admin_engine = create_engine(ADMIN_URL)


@pytest.fixture(scope="session", autouse=True)
def migrated_schema():
    """Construye el esquema con las migraciones reales (incluidas las politicas RLS), no con create_all."""
    with admin_engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    command.upgrade(config, "head")


@pytest.fixture(autouse=True)
def clean_db(migrated_schema):
    from app.core import ratelimit

    ratelimit.reset()
    shutil.rmtree(os.environ["STORAGE_DIR"], ignore_errors=True)
    with admin_engine.begin() as conn:
        tables = conn.execute(text(
            "select string_agg(quote_ident(tablename), ', ') from pg_tables "
            "where schemaname = 'public' and tablename <> 'alembic_version'")).scalar()
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


def limit_secretary_to_case_access() -> None:
    # Sin cases:approve, el usuario solo ve expedientes restringidos que se le conceden por caso.
    # Las pruebas de restriccion lo usan para no depender de que la secretaria sea lawyer-equivalente.
    with admin_engine.begin() as conn:
        conn.execute(text(
            "DELETE FROM role_permissions rp USING roles r, permissions p "
            "WHERE rp.role_id = r.id AND rp.permission_id = p.id "
            "AND r.name = 'secretaria' AND p.code = 'cases:approve'"))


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
