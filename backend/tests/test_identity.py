import time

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


def test_secretary_has_same_permissions_as_lawyer(client):
    bootstrap(client)
    login(client)
    r = client.post("/api/v1/users", json={
        "email": "s@a.cl", "full_name": "Secretaria", "password": PASSWORD, "role": "secretaria"})
    assert r.status_code == 201

    sec = new_client()
    assert login(sec, "s@a.cl").status_code == 200
    assert sec.get("/api/v1/users").status_code == 200
    assert sec.get("/api/v1/audit").status_code == 200
    assert sorted(sec.get("/api/v1/auth/me").json()["permissions"]) == sorted(client.get("/api/v1/auth/me").json()["permissions"])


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
    enabled = c.post("/api/v1/auth/mfa/enable", json={"code": totp.now()}).json()
    assert enabled["user"]["mfa_enabled"] is True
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
    ok = other.post("/api/v1/auth/login", json={"email": "abogado@a.cl", "password": PASSWORD, "code": totp.at(time.time() + 30)})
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


def test_totp_code_cannot_be_replayed(client):
    bootstrap(client)
    login(client)
    totp = _enable_mfa(client)
    code = totp.at(time.time() + 30)
    creds = {"email": "abogado@a.cl", "password": PASSWORD, "code": code}
    assert new_client().post("/api/v1/auth/login", json=creds).status_code == 200
    assert new_client().post("/api/v1/auth/login", json=creds).status_code == 401


def test_enabling_code_cannot_be_reused_to_log_in(client):
    import pyotp

    bootstrap(client)
    login(client)
    secret = client.post("/api/v1/auth/mfa/setup").json()["secret"]
    code = pyotp.TOTP(secret).now()
    assert client.post("/api/v1/auth/mfa/enable", json={"code": code}).status_code == 200
    r = new_client().post("/api/v1/auth/login", json={"email": "abogado@a.cl", "password": PASSWORD, "code": code})
    assert r.status_code == 401


def test_disabling_mfa_needs_password_and_code(client):
    bootstrap(client)
    login(client)
    totp = _enable_mfa(client)
    code = totp.at(time.time() + 30)
    assert client.post("/api/v1/auth/mfa/disable", json={"code": code, "password": "equivocada-12345"}).status_code == 422
    assert client.post("/api/v1/auth/mfa/disable", json={"code": code, "password": PASSWORD}).json()["mfa_enabled"] is False


def test_admin_can_reset_mfa_of_locked_out_user(client):
    bootstrap(client)
    login(client)
    uid = client.post("/api/v1/users", json={
        "email": "s@a.cl", "full_name": "Secretaria", "password": PASSWORD, "role": "secretaria"}).json()["id"]
    sec = new_client()
    login(sec, "s@a.cl")
    _enable_mfa(sec)
    pending = new_client().post("/api/v1/auth/login", json={"email": "s@a.cl", "password": PASSWORD})
    assert pending.json()["detail"] == "mfa_required"
    assert client.post(f"/api/v1/users/{uid}/mfa/reset").json()["mfa_enabled"] is False
    assert login(new_client(), "s@a.cl").status_code == 200
    assert new_client().post("/api/v1/users/1/mfa/reset").status_code == 401


def test_settings_reject_weak_keys():
    import pytest
    from pydantic import ValidationError

    from app.core.config import Settings

    good_file_key = "MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE="
    with pytest.raises(ValidationError):
        Settings(secret_key="corta", file_key=good_file_key)
    with pytest.raises(ValidationError):
        Settings(secret_key="x" * 40, file_key="no-es-una-clave-fernet")


def _token_from(outbox) -> str:
    return outbox.sent[-1][2].split("token=")[1].split()[0]


def test_password_reset_flow(client, outbox):
    bootstrap(client)
    assert client.post("/api/v1/auth/password-reset/request", json={"email": "abogado@a.cl"}).status_code == 202
    assert outbox.sent[0][0] == "abogado@a.cl"
    token = _token_from(outbox)
    new_password = "nueva-clave-recuperada-1"
    assert client.post("/api/v1/auth/password-reset/confirm", json={"token": token, "new_password": new_password}).status_code == 204
    assert login(new_client(), password=new_password).status_code == 200
    assert login(new_client()).status_code == 401
    again = client.post("/api/v1/auth/password-reset/confirm", json={"token": token, "new_password": "otra-clave-distinta-12"})
    assert again.status_code == 422


def test_password_reset_does_not_reveal_accounts(client, outbox):
    bootstrap(client)
    r = client.post("/api/v1/auth/password-reset/request", json={"email": "nadie@a.cl"})
    assert r.status_code == 202 and outbox.sent == []


def test_password_reset_token_expires_and_new_request_invalidates_old(client, outbox):
    from app.core.db import system_session
    from app.modules.identity.models import PasswordResetToken
    from app.core.db import utcnow
    from datetime import timedelta

    bootstrap(client)
    client.post("/api/v1/auth/password-reset/request", json={"email": "abogado@a.cl"})
    first = _token_from(outbox)
    client.post("/api/v1/auth/password-reset/request", json={"email": "abogado@a.cl"})
    second = _token_from(outbox)
    body = {"new_password": "nueva-clave-recuperada-1"}
    assert client.post("/api/v1/auth/password-reset/confirm", json={"token": first, **body}).status_code == 422
    with system_session() as db:
        for t in db.query(PasswordResetToken).all():
            t.expires_at = utcnow() - timedelta(minutes=1)
        db.commit()
    assert client.post("/api/v1/auth/password-reset/confirm", json={"token": second, **body}).status_code == 422


def test_password_reset_disabled_without_smtp(client):
    bootstrap(client)
    assert client.get("/api/v1/auth/features").json() == {"password_reset": False, "email_notifications": False, "whatsapp": False}
    assert client.post("/api/v1/auth/password-reset/request", json={"email": "abogado@a.cl"}).status_code == 503


def _enable_with_codes(c):
    import pyotp

    secret = c.post("/api/v1/auth/mfa/setup").json()["secret"]
    totp = pyotp.TOTP(secret)
    codes = c.post("/api/v1/auth/mfa/enable", json={"code": totp.now()}).json()["backup_codes"]
    return totp, codes


def test_backup_codes_are_single_use_and_log_in(client):
    bootstrap(client)
    login(client)
    _, codes = _enable_with_codes(client)
    assert len(codes) == 8 and len(set(codes)) == 8
    creds = {"email": "abogado@a.cl", "password": PASSWORD}
    assert new_client().post("/api/v1/auth/login", json={**creds, "code": codes[0]}).status_code == 200
    assert new_client().post("/api/v1/auth/login", json={**creds, "code": codes[0]}).status_code == 401
    assert new_client().post("/api/v1/auth/login", json={**creds, "code": codes[1].lower().replace("-", " ")}).status_code == 200


def test_backup_codes_are_stored_hashed(client):
    from app.core.db import system_session
    from app.modules.identity.models import MfaBackupCode

    bootstrap(client)
    login(client)
    _, codes = _enable_with_codes(client)
    with system_session() as db:
        stored = {row.code_hash for row in db.query(MfaBackupCode).all()}
    assert len(stored) == 8
    assert all(c.replace("-", "") not in h for c in codes for h in stored)


def test_regenerating_backup_codes_invalidates_old_ones(client):
    import time as _time

    bootstrap(client)
    login(client)
    totp, old = _enable_with_codes(client)
    bad = client.post("/api/v1/auth/mfa/backup-codes", json={"code": totp.at(_time.time() + 30), "password": "equivocada-12345"})
    assert bad.status_code == 422
    fresh = client.post("/api/v1/auth/mfa/backup-codes", json={"code": totp.at(_time.time() + 30), "password": PASSWORD}).json()["backup_codes"]
    creds = {"email": "abogado@a.cl", "password": PASSWORD}
    assert new_client().post("/api/v1/auth/login", json={**creds, "code": old[0]}).status_code == 401
    assert new_client().post("/api/v1/auth/login", json={**creds, "code": fresh[0]}).status_code == 200


def test_wrong_backup_codes_count_towards_lockout(client):
    bootstrap(client)
    login(client)
    _enable_with_codes(client)
    creds = {"email": "abogado@a.cl", "password": PASSWORD}
    for _ in range(5):
        new_client().post("/api/v1/auth/login", json={**creds, "code": "AAAAA-AAAAA"})
    assert new_client().post("/api/v1/auth/login", json={**creds, "code": "AAAAA-AAAAA"}).status_code == 401


def test_logout_revokes_a_copied_session_token(client):
    from fastapi.testclient import TestClient

    from app.main import app

    bootstrap(client)
    login(client)
    stolen = TestClient(app)
    stolen.cookies.set("orbit_session", client.cookies["orbit_session"])
    assert stolen.get("/api/v1/auth/me").status_code == 200
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert stolen.get("/api/v1/auth/me").status_code == 401
