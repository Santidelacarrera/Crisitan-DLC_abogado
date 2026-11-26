import pytest
from cryptography.fernet import Fernet

from app import preflight
from app.core.config import settings


def levels(checks):
    return {c.name: c.level for c in checks}


@pytest.fixture
def production_like(monkeypatch):
    values = {
        "cookie_secure": True, "secret_key": "Zq7!vN2$kR9#xW4^mT6&yB8*cD1@fG3(hJ5)", "file_key": Fernet.generate_key().decode(),
        "database_url": "postgresql+psycopg://orbit_app:Un-Secreto-Largo-123@db:5432/orbit",
        "allow_org_signup": False, "mfa_required": True, "trusted_proxy_hops": 1, "redis_url": "redis://redis:6379/0",
        "clamav_host": "clamav", "process_inline": False, "llm_enabled": False, "llm_extraction_enabled": False,
        "metrics_token": None, "smtp_host": None,
    }
    for key, value in values.items():
        monkeypatch.setattr(settings, key, value)


def test_a_correct_production_configuration_has_no_failures_or_warnings(production_like):
    result = preflight.run_checks()
    assert [c for c in result if c.level != preflight.OK] == []


def test_the_shipped_development_configuration_is_rejected(monkeypatch):
    monkeypatch.setattr(settings, "cookie_secure", False)
    monkeypatch.setattr(settings, "secret_key", "dev-secret-key-at-least-32-bytes-long!!")
    monkeypatch.setattr(settings, "file_key", "MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE=")
    monkeypatch.setattr(settings, "database_url", "postgresql+psycopg://orbit_app:orbit_app_dev@db:5432/orbit")
    result = levels(preflight.run_checks())
    assert result["Cookies solo por HTTPS (COOKIE_SECURE)"] == preflight.FAIL
    assert result["SECRET_KEY propia"] == preflight.FAIL
    assert result["FILE_KEY propia"] == preflight.FAIL
    assert result["Contrasena de la base de datos"] == preflight.FAIL


@pytest.mark.parametrize("secret", ["change-me-with-32-random-bytes-minimum", "local-dev-secret-key-not-for-production-use-1234", "a" * 40])
def test_example_or_low_entropy_secret_keys_fail(production_like, monkeypatch, secret):
    monkeypatch.setattr(settings, "secret_key", secret)
    assert levels(preflight.run_checks())["SECRET_KEY propia"] == preflight.FAIL


def test_optional_controls_are_warnings_not_failures(production_like, monkeypatch):
    for key, value in {"redis_url": None, "clamav_host": None, "process_inline": True, "trusted_proxy_hops": 0,
                       "allow_org_signup": True}.items():
        monkeypatch.setattr(settings, key, value)
    result = levels(preflight.run_checks())
    warned = [name for name, level in result.items() if level == preflight.WARN]
    assert len(warned) == 5 and preflight.FAIL not in result.values()


def test_active_llm_features_are_flagged_for_a_conscious_decision(production_like, monkeypatch):
    monkeypatch.setattr(settings, "llm_enabled", True)
    monkeypatch.setattr(settings, "llm_extraction_enabled", True)
    result = levels(preflight.run_checks())
    assert result["Modo LLM activo"] == preflight.WARN and result["Extraccion con LLM activa"] == preflight.WARN


def test_database_checks_see_the_unprivileged_role_rls_and_migrations(production_like):
    result = levels(preflight.run_checks())
    assert result["Rol de la aplicacion sin privilegios"] == preflight.OK
    assert result["RLS en todas las tablas de negocio"] == preflight.OK
    assert result["Migraciones al dia"] == preflight.OK


def test_missing_storage_folder_is_created_but_an_impossible_one_fails(production_like, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path / "nueva" / "carpeta"))
    assert levels(preflight.run_checks())["Carpeta de archivos escribible"] == preflight.OK
    (tmp_path / "es-un-archivo").write_text("x")
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path / "es-un-archivo" / "dentro"))
    assert levels(preflight.run_checks())["Carpeta de archivos escribible"] == preflight.FAIL


def test_exit_code_reflects_failures_and_strict_warnings(production_like, monkeypatch, capsys):
    monkeypatch.setattr(preflight.sys, "argv", ["preflight"])
    assert preflight.main() == 0
    monkeypatch.setattr(settings, "redis_url", None)
    assert preflight.main() == 0
    monkeypatch.setattr(preflight.sys, "argv", ["preflight", "--strict"])
    assert preflight.main() == 1
    monkeypatch.setattr(preflight.sys, "argv", ["preflight"])
    monkeypatch.setattr(settings, "cookie_secure", False)
    assert preflight.main() == 1
    assert "FALLO" in capsys.readouterr().out


def test_secrets_are_read_from_files_and_an_environment_variable_wins(monkeypatch, tmp_path):
    from app.core.config import Settings

    key = Fernet.generate_key().decode()
    (tmp_path / "file_key").write_text(key + "\n")
    (tmp_path / "secret_key").write_text("s" * 40 + "\n")
    monkeypatch.delenv("FILE_KEY")
    monkeypatch.delenv("SECRET_KEY")
    from_files = Settings(_secrets_dir=tmp_path, _env_file=None)
    assert from_files.file_key == key and from_files.secret_key == "s" * 40

    monkeypatch.setenv("SECRET_KEY", "e" * 40)
    assert Settings(_secrets_dir=tmp_path, _env_file=None).secret_key == "e" * 40


def test_mfa_policy_blocks_business_routes_until_mfa_is_enabled(client, monkeypatch):
    from tests.conftest import bootstrap, login
    from tests.test_identity import _enable_mfa

    bootstrap(client)
    login(client)
    monkeypatch.setattr(settings, "mfa_required", True)
    assert client.get("/api/v1/cases").json()["detail"] == "mfa_setup_required"
    assert client.get("/api/v1/auth/me").status_code == 200
    _enable_mfa(client)
    assert client.get("/api/v1/cases").status_code == 200
