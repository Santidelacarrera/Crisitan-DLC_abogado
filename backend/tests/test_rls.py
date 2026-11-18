import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.config import settings
from app.core.db import SessionLocal, bind_org, system_session
from app.main import app
from tests.conftest import bootstrap, login


@pytest.fixture
def two_orgs(client, monkeypatch):
    monkeypatch.setattr(settings, "allow_org_signup", True)
    bootstrap(client)
    login(client)
    other = TestClient(app)
    bootstrap(other, org="Estudio B", email="b@b.cl")
    login(other, "b@b.cl")
    for c, name in ((client, "Cliente de A"), (other, "Cliente de B")):
        cid = c.post("/api/v1/clients", json={"name": name}).json()["id"]
        c.post("/api/v1/cases", json={"name": f"Caso {name}", "client_id": cid})
    return client, other


def count(db, table: str) -> int:
    return db.execute(text(f"select count(*) from {table}")).scalar()


def test_application_role_is_not_privileged():
    with SessionLocal() as db:
        row = db.execute(text("select rolsuper, rolbypassrls from pg_roles where rolname = current_user")).one()
    assert row == (False, False)


def test_no_organization_context_means_no_rows(two_orgs):
    with SessionLocal() as db:
        for table in ("clients", "legal_cases", "users", "organizations", "audit_logs", "user_roles", "role_permissions"):
            assert count(db, table) == 0, table


def test_each_organization_only_sees_its_own_rows_even_without_application_filters(two_orgs):
    with SessionLocal() as db:
        bind_org(db, 1)
        names = {r[0] for r in db.execute(text("select name from clients"))}
        assert names == {"Cliente de A"}
        assert count(db, "legal_cases") == 1 and count(db, "organizations") == 1
        assert count(db, "users") == 1 and count(db, "user_roles") == 1 and count(db, "roles") == 2
    with SessionLocal() as db:
        bind_org(db, 2)
        assert {r[0] for r in db.execute(text("select name from clients"))} == {"Cliente de B"}


def test_cannot_write_rows_for_another_organization(two_orgs):
    with SessionLocal() as db:
        bind_org(db, 1)
        with pytest.raises(DBAPIError):
            db.execute(text("insert into clients (organization_id, name, status, created_at, updated_at) "
                            "values (2, 'Intruso', 'active', now(), now())"))
        db.rollback()


def test_cannot_modify_or_delete_other_organizations_rows(two_orgs):
    with SessionLocal() as db:
        bind_org(db, 1)
        assert db.execute(text("update clients set name = 'Tomado' where name = 'Cliente de B'")).rowcount == 0
        assert db.execute(text("delete from legal_cases where name like '%Cliente de B'")).rowcount == 0
        db.commit()
    with system_session() as db:
        assert {r[0] for r in db.execute(text("select name from clients"))} == {"Cliente de A", "Cliente de B"}


def test_organization_context_does_not_leak_between_sessions(two_orgs):
    with SessionLocal() as db:
        bind_org(db, 1)
        db.commit()
        assert count(db, "clients") == 1
    for _ in range(5):
        with SessionLocal() as db:
            assert count(db, "clients") == 0


def test_system_context_is_explicit_and_sees_all(two_orgs):
    with system_session() as db:
        assert count(db, "clients") == 2 and count(db, "organizations") == 2


def test_failed_login_audit_rows_are_hidden_from_tenants(two_orgs):
    client, _ = two_orgs
    TestClient(app).post("/api/v1/auth/login", json={"email": "a@x.cl", "password": "no-importa-123456"})
    with SessionLocal() as db:
        bind_org(db, 1)
        assert db.execute(text("select count(*) from audit_logs where organization_id is null")).scalar() == 0
    with system_session() as db:
        assert db.execute(text("select count(*) from audit_logs where action = 'auth.login_failed'")).scalar() == 1
    assert "auth.login_failed" not in [a["action"] for a in client.get("/api/v1/audit").json()]


def test_every_table_has_row_level_security_except_reference_data():
    # Si agregas una tabla nueva, esta prueba falla hasta que le definas una politica (o la justifiques aqui).
    reference_tables = {"alembic_version", "permissions"}
    with system_session() as db:
        rows = db.execute(text(
            "select relname from pg_class where relkind = 'r' and relnamespace = 'public'::regnamespace "
            "and not relrowsecurity")).scalars().all()
    assert set(rows) == reference_tables
