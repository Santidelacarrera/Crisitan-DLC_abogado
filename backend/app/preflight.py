"""Verificacion previa al despliegue: revisa la configuracion real y la base de datos antes de recibir datos de clientes.

Uso (desde backend/, con el mismo .env que usara la API):  python -m app.preflight [--strict]
Termina con codigo 1 si hay algun FALLO (con --strict, tambien si hay AVISOS).
"""
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text

from app.core.config import settings
from app.core.db import engine

WEAK_SECRET_MARKERS = ("dev-secret", "change-me", "test-secret", "local-dev", "not-for-production", "container-test", "ci-secret")
KNOWN_DEV_FILE_KEYS = {"MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE="}
KNOWN_DEV_DB_PASSWORDS = {"orbit_app_dev", "orbit_dev", "postgres", "password", ""}
TABLES_WITHOUT_RLS = {"alembic_version", "permissions"}

OK, WARN, FAIL = "OK", "AVISO", "FALLO"


@dataclass
class Check:
    name: str
    level: str
    detail: str


def _db_checks() -> list[Check]:
    checks: list[Check] = []
    try:
        with engine.connect() as conn:
            role = conn.execute(text("select current_user, rolsuper, rolbypassrls from pg_roles where rolname = current_user")).one()
            unprotected = set(conn.execute(text(
                "select relname from pg_class where relkind = 'r' and relnamespace = 'public'::regnamespace "
                "and not relrowsecurity")).scalars()) - TABLES_WITHOUT_RLS
            current = conn.execute(text("select version_num from alembic_version")).scalar()
    except Exception as exc:
        return [Check("Base de datos", FAIL, f"no se pudo consultar ({type(exc).__name__})")]

    checks.append(Check("Rol de la aplicacion sin privilegios", FAIL if (role[1] or role[2]) else OK,
                        f"{role[0]}: superusuario={role[1]}, bypassrls={role[2]}" if (role[1] or role[2]) else f"{role[0]} no es superusuario ni omite RLS"))
    checks.append(Check("RLS en todas las tablas de negocio", FAIL if unprotected else OK,
                        f"sin RLS: {sorted(unprotected)}" if unprotected else "todas las tablas tienen politicas"))
    head = ScriptDirectory.from_config(_alembic_config()).get_current_head()
    checks.append(Check("Migraciones al dia", FAIL if current != head else OK,
                        f"base en {current}, ultima {head}: ejecuta alembic upgrade head" if current != head else f"en {head}"))
    return checks


def _alembic_config() -> Config:
    root = Path(__file__).resolve().parents[1]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "migrations"))
    return config


def run_checks() -> list[Check]:
    s = settings
    checks: list[Check] = []

    checks.append(Check("Cookies solo por HTTPS (COOKIE_SECURE)", OK if s.cookie_secure else FAIL,
                        "activo" if s.cookie_secure else "COOKIE_SECURE=false: las sesiones viajarian sin cifrar"))

    weak = [m for m in WEAK_SECRET_MARKERS if m in s.secret_key.lower()]
    checks.append(Check("SECRET_KEY propia", FAIL if weak or len(set(s.secret_key)) < 10 else OK,
                        f"parece un valor de ejemplo ({weak[0]})" if weak else "no parece un valor de ejemplo"))

    checks.append(Check("FILE_KEY propia", FAIL if s.file_key in KNOWN_DEV_FILE_KEYS else OK,
                        "es la clave de desarrollo publicada en el repositorio" if s.file_key in KNOWN_DEV_FILE_KEYS else "no es una clave conocida"))

    password = urlparse(s.database_url).password or ""
    checks.append(Check("Contrasena de la base de datos", FAIL if password in KNOWN_DEV_DB_PASSWORDS else OK,
                        "es una contrasena de desarrollo o vacia" if password in KNOWN_DEV_DB_PASSWORDS else "no es una contrasena conocida"))

    checks.append(Check("Registro de organizaciones cerrado", OK if not s.allow_org_signup else WARN,
                        "ALLOW_ORG_SIGNUP=false" if not s.allow_org_signup else "ALLOW_ORG_SIGNUP=true: cualquiera puede crear una organizacion"))

    checks.append(Check("MFA obligatorio (MFA_REQUIRED)", OK if s.mfa_required else WARN,
                        "sin MFA solo se accede al perfil" if s.mfa_required else "MFA_REQUIRED=false: se puede operar solo con contrasena"))

    checks.append(Check("IP real tras el proxy (TRUSTED_PROXY_HOPS)", OK if s.trusted_proxy_hops >= 1 else WARN,
                        f"{s.trusted_proxy_hops} proxy(s) de confianza" if s.trusted_proxy_hops >= 1 else "0: el limite de intentos vera la IP del proxy"))

    checks.append(Check("Limite de intentos compartido (REDIS_URL)", OK if s.redis_url else WARN,
                        "Redis configurado" if s.redis_url else "sin Redis: el limite es por proceso"))

    checks.append(Check("Antivirus (CLAMAV_HOST)", OK if s.clamav_host else WARN,
                        "ClamAV configurado" if s.clamav_host else "las cargas no se escanean"))

    checks.append(Check("Procesamiento solo por el worker (PROCESS_INLINE=false)", OK if not s.process_inline else WARN,
                        "solo el worker procesa" if not s.process_inline else "la API procesa en segundo plano: sin reintentos si cae"))

    if s.metrics_token:
        checks.append(Check("METRICS_TOKEN", OK if len(s.metrics_token) >= 24 else WARN,
                            "largo suficiente" if len(s.metrics_token) >= 24 else "menos de 24 caracteres"))

    if s.llm_enabled:
        checks.append(Check("Modo LLM activo", WARN,
                            f"los datos de expedientes se envian a {s.llm_base_url or s.llm_provider}: confirma la decision y el contrato con el proveedor"))
    if s.llm_extraction_enabled:
        checks.append(Check("Extraccion con LLM activa", WARN, "el texto completo de los documentos se envia al proveedor del LLM"))

    if s.smtp_host:
        checks.append(Check("SMTP", OK if s.smtp_password else WARN, "con credenciales" if s.smtp_password else "SMTP sin contrasena"))

    try:
        Path(s.storage_dir).mkdir(parents=True, exist_ok=True)  # la aplicacion tambien la crea al guardar
        with tempfile.NamedTemporaryFile(dir=Path(s.storage_dir), delete=True):
            pass
        checks.append(Check("Carpeta de archivos escribible", OK, s.storage_dir))
    except OSError as exc:
        checks.append(Check("Carpeta de archivos escribible", FAIL, f"{s.storage_dir}: {type(exc).__name__}"))

    return checks + _db_checks()


def main() -> int:
    strict = "--strict" in sys.argv
    checks = run_checks()
    width = max(len(c.name) for c in checks)
    for c in checks:
        print(f"[{c.level:<6}] {c.name:<{width}}  {c.detail}")
    fails = sum(c.level == FAIL for c in checks)
    warns = sum(c.level == WARN for c in checks)
    print(f"\n{fails} fallo(s), {warns} aviso(s).")
    return 1 if fails or (strict and warns) else 0


if __name__ == "__main__":
    raise SystemExit(main())
