from pathlib import Path

from app.core.config import Settings
from scripts.api_doc import iter_routes, render

DOCS = Path(__file__).resolve().parents[2] / "docs"

# Unicos endpoints que no exigen sesion. Si agregas uno, hazlo aqui de forma consciente.
PUBLIC_ENDPOINTS = {
    ("GET", "/api/health"),
    ("POST", "/api/v1/auth/bootstrap"),
    ("GET", "/api/v1/auth/features"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/password-reset/confirm"),
    ("POST", "/api/v1/auth/password-reset/request"),
    # Webhook de Meta: sin sesion, pero solo acepta cuerpos firmados con WHATSAPP_APP_SECRET (o el token de verificacion).
    ("GET", "/api/v1/whatsapp/webhook"),
    ("POST", "/api/v1/whatsapp/webhook"),
}


def normalized(text: str) -> str:
    return text.replace("\r\n", "\n")


def test_api_doc_is_up_to_date():
    committed = normalized((DOCS / "API.md").read_text(encoding="utf-8"))
    assert committed == render(), "docs/API.md desactualizado: ejecuta PYTHONPATH=. python scripts/api_doc.py"


def test_only_expected_endpoints_are_public():
    from scripts.api_doc import required_permission

    public = {
        (method, prefix + route.path)
        for prefix, route in iter_routes() if route.include_in_schema
        for method in route.methods - {"HEAD", "OPTIONS"}
        if required_permission(route) == "Publica"
    }
    assert public == PUBLIC_ENDPOINTS


def test_every_setting_is_documented_in_deployment_guide():
    guide = normalized((DOCS / "DEPLOYMENT.md").read_text(encoding="utf-8"))
    missing = [name.upper() for name in Settings.model_fields if name.upper() not in guide]
    assert not missing, f"variables sin documentar en docs/DEPLOYMENT.md: {missing}"


def test_database_diagram_mentions_every_table():
    from app.core.db import Base

    diagram = normalized((DOCS / "DATABASE.md").read_text(encoding="utf-8"))
    missing = [t for t in Base.metadata.tables if f"    {t} {{" not in diagram]
    assert not missing, f"tablas fuera de docs/DATABASE.md: {missing}; ejecuta scripts/er_diagram.py"
