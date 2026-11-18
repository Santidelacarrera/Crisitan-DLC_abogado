from fastapi.testclient import TestClient

from app.main import app
from tests.conftest import PASSWORD, bootstrap, login


def new_client() -> TestClient:
    return TestClient(app)


def test_login_and_me(client):
    bootstrap(client)
    assert login(client).status_code == 200
    me = client.get("/api/v1/auth/me").json()
    assert me["roles"] == ["abogado_principal"]
    assert "users:manage" in me["permissions"]


def test_wrong_password_rejected_and_audited(client):
    bootstrap(client)
    assert login(client, password="otra-clave-123456").status_code == 401
    login(client)
    actions = [a["action"] for a in client.get("/api/v1/audit").json()]
    assert "auth.login" in actions


def test_lockout_after_repeated_failures(client):
    bootstrap(client)
    for _ in range(5):
        login(client, password="mala-clave-123456")
    assert login(client).status_code == 401


def test_unauthenticated_blocked(client):
    assert client.get("/api/v1/auth/me").status_code == 401


def test_csrf_required_on_mutations(client):
    bootstrap(client)
    login(client)
    del client.headers["x-csrf-token"]
    r = client.post("/api/v1/users", json={
        "email": "s@a.cl", "full_name": "Secretaria", "password": PASSWORD, "role": "secretaria"})
    assert r.status_code == 403 and r.json()["detail"] == "csrf_failed"


def test_secretary_cannot_manage_users_or_read_audit(client):
    bootstrap(client)
    login(client)
    r = client.post("/api/v1/users", json={
        "email": "s@a.cl", "full_name": "Secretaria", "password": PASSWORD, "role": "secretaria"})
    assert r.status_code == 201

    sec = new_client()
    assert login(sec, "s@a.cl").status_code == 200
    assert sec.get("/api/v1/users").status_code == 403
    assert sec.get("/api/v1/audit").status_code == 403
    assert "cases:approve" not in sec.get("/api/v1/auth/me").json()["permissions"]


def test_org_signup_closed_by_default(client):
    bootstrap(client)
    other = new_client()
    r = other.post("/api/v1/auth/bootstrap", json={
        "organization_name": "Estudio B", "email": "b@b.cl", "full_name": "Abogado B", "password": PASSWORD})
    assert r.status_code == 403


def test_cross_org_user_not_visible(client, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "allow_org_signup", True)
    bootstrap(client)
    login(client)
    other = new_client()
    bootstrap(other, org="Estudio B", email="b@b.cl")
    login(other, "b@b.cl")
    assert [u["email"] for u in other.get("/api/v1/users").json()] == ["b@b.cl"]
    assert other.patch("/api/v1/users/1/deactivate").status_code == 404


def test_deactivated_user_loses_access(client):
    bootstrap(client)
    login(client)
    uid = client.post("/api/v1/users", json={
        "email": "s@a.cl", "full_name": "Secretaria", "password": PASSWORD, "role": "secretaria"}).json()["id"]
    sec = new_client()
    login(sec, "s@a.cl")
    client.patch(f"/api/v1/users/{uid}/deactivate")
    assert sec.get("/api/v1/auth/me").status_code == 401
