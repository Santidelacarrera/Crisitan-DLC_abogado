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


def _enable_mfa(c):
    import pyotp

    secret = c.post("/api/v1/auth/mfa/setup").json()["secret"]
    totp = pyotp.TOTP(secret)
    assert c.post("/api/v1/auth/mfa/enable", json={"code": totp.now()}).json()["mfa_enabled"] is True
    return totp


def test_mfa_required_on_login_once_enabled(client):
    bootstrap(client)
    login(client)
    totp = _enable_mfa(client)

    other = new_client()
    r = other.post("/api/v1/auth/login", json={"email": "abogado@a.cl", "password": PASSWORD})
    assert r.status_code == 401 and r.json()["detail"] == "mfa_required"
    bad = other.post("/api/v1/auth/login", json={"email": "abogado@a.cl", "password": PASSWORD, "code": "000000"})
    assert bad.status_code == 401 and bad.json()["detail"] == "invalid_credentials"
    ok = other.post("/api/v1/auth/login", json={"email": "abogado@a.cl", "password": PASSWORD, "code": totp.now()})
    assert ok.status_code == 200


def test_mfa_enable_rejects_wrong_code(client):
    bootstrap(client)
    login(client)
    client.post("/api/v1/auth/mfa/setup")
    assert client.post("/api/v1/auth/mfa/enable", json={"code": "123456"}).status_code == 422
    assert client.get("/api/v1/auth/me").json()["mfa_enabled"] is False


def test_password_change_revokes_other_sessions(client):
    bootstrap(client)
    login(client)
    other = new_client()
    login(other)
    new_password = "otra-clave-muy-segura-1"
    r = client.post("/api/v1/auth/password", json={"current_password": PASSWORD, "new_password": new_password})
    assert r.status_code == 200
    client.headers["x-csrf-token"] = client.cookies["orbit_csrf"]
    assert client.get("/api/v1/auth/me").status_code == 200
    assert other.get("/api/v1/auth/me").status_code == 401
    assert login(new_client(), password=new_password).status_code == 200


def test_password_change_requires_current_password(client):
    bootstrap(client)
    login(client)
    r = client.post("/api/v1/auth/password", json={"current_password": "equivocada-12345", "new_password": "otra-clave-muy-segura-1"})
    assert r.status_code == 422


def test_admin_reset_password_and_change_role(client):
    bootstrap(client)
    login(client)
    uid = client.post("/api/v1/users", json={
        "email": "s@a.cl", "full_name": "Secretaria", "password": PASSWORD, "role": "secretaria"}).json()["id"]
    sec = new_client()
    login(sec, "s@a.cl")
    assert client.patch(f"/api/v1/users/{uid}/password", json={"new_password": "reseteada-clave-123"}).status_code == 200
    assert sec.get("/api/v1/auth/me").status_code == 401
    assert login(new_client(), "s@a.cl", "reseteada-clave-123").status_code == 200

    assert client.patch(f"/api/v1/users/{uid}/role", json={"role": "abogado_principal"}).json()["roles"] == ["abogado_principal"]
    assert client.patch("/api/v1/users/1/role", json={"role": "secretaria"}).status_code == 422
    assert client.patch(f"/api/v1/users/{uid}/role", json={"role": "inexistente"}).status_code == 422


def test_login_is_rate_limited(client):
    bootstrap(client)
    codes = [client.post("/api/v1/auth/login", json={"email": "x@a.cl", "password": "no-importa-123456"}).status_code for _ in range(32)]
    assert codes[0] == 401 and codes[-1] == 429
