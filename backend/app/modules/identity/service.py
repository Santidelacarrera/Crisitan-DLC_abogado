from datetime import timedelta

import hashlib
import hmac
import secrets
import time

import pyotp
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import utcnow
from app.core.security import decrypt_secret, hash_password, verify_password
from app.modules.identity.models import MfaBackupCode, Organization, Permission, Role, User
from app.modules.identity.permissions import ALL_PERMISSIONS, DEFAULT_ROLES


class AuthError(Exception):
    pass


def _ensure_permissions(db: Session) -> dict[str, Permission]:
    existing = {p.code: p for p in db.scalars(select(Permission))}
    for code in ALL_PERMISSIONS:
        if code not in existing:
            existing[code] = Permission(code=code)
            db.add(existing[code])
    db.flush()
    return existing


def create_organization(db: Session, name: str, owner_email: str, owner_name: str, password: str) -> User:
    perms = _ensure_permissions(db)
    org = Organization(name=name)
    db.add(org)
    db.flush()
    roles = {}
    for role_name, codes in DEFAULT_ROLES.items():
        roles[role_name] = Role(
            organization_id=org.id, name=role_name, permissions=[perms[c] for c in codes]
        )
        db.add(roles[role_name])
    owner = User(
        organization_id=org.id,
        email=owner_email.lower(),
        full_name=owner_name,
        password_hash=hash_password(password),
        roles=[roles["abogado_principal"]],
    )
    db.add(owner)
    db.flush()
    return owner


def create_user(
    db: Session, org_id: int, email: str, full_name: str, password: str, role_name: str
) -> User:
    role = db.scalar(select(Role).where(Role.organization_id == org_id, Role.name == role_name))
    if role is None:
        raise ValueError("role_not_found")
    user = User(
        organization_id=org_id,
        email=email.lower(),
        full_name=full_name,
        password_hash=hash_password(password),
        roles=[role],
    )
    db.add(user)
    db.flush()
    return user


def mfa_code_valid(user: User, code: str | None) -> bool:
    """Acepta +-1 paso de 30 s y rechaza reutilizar un codigo ya consumido (anti-repeticion)."""
    code = (code or "").strip()
    if not user.mfa_secret_enc or len(code) != 6 or not code.isdigit():
        return False
    totp = pyotp.TOTP(decrypt_secret(user.mfa_secret_enc))
    current = int(time.time() // 30)
    for step in (current - 1, current, current + 1):
        if step <= (user.mfa_last_step or 0):
            continue
        if hmac.compare_digest(totp.at(step * 30), code):
            user.mfa_last_step = step
            return True
    return False


BACKUP_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
BACKUP_CODE_COUNT = 8


def _normalize_backup(code: str) -> str:
    return "".join(ch for ch in code.upper() if ch.isalnum())


def _backup_hash(code: str) -> str:
    # HMAC con la clave del servidor: un volcado de la base no permite probar codigos sin ella.
    return hmac.new(settings.secret_key.encode(), _normalize_backup(code).encode(), hashlib.sha256).hexdigest()


def generate_backup_codes(db: Session, user: User) -> list[str]:
    db.execute(delete(MfaBackupCode).where(MfaBackupCode.user_id == user.id))
    codes = ["".join(secrets.choice(BACKUP_ALPHABET) for _ in range(10)) for _ in range(BACKUP_CODE_COUNT)]
    for code in codes:
        db.add(MfaBackupCode(user_id=user.id, code_hash=_backup_hash(code)))
    return [f"{c[:5]}-{c[5:]}" for c in codes]


def consume_backup_code(db: Session, user: User, code: str) -> bool:
    if len(_normalize_backup(code)) != 10:
        return False
    row = db.scalar(select(MfaBackupCode).where(
        MfaBackupCode.user_id == user.id, MfaBackupCode.code_hash == _backup_hash(code),
        MfaBackupCode.used_at.is_(None)))
    if row is None:
        return False
    row.used_at = utcnow()
    return True


def second_factor_valid(db: Session, user: User, code: str | None) -> bool:
    return bool(code) and (mfa_code_valid(user, code) or consume_backup_code(db, user, code))


def authenticate(db: Session, email: str, password: str, code: str | None = None) -> User:
    user = db.scalar(select(User).where(User.email == email.lower()))
    now = utcnow()
    if user and user.locked_until and user.locked_until > now:
        raise AuthError("locked")
    ok = verify_password(password, user.password_hash if user else None)
    if user is None or not ok or not user.is_active:
        if user and not ok:
            user.failed_logins += 1
            if user.failed_logins >= settings.max_failed_logins:
                user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
                user.failed_logins = 0
        raise AuthError("invalid")
    if user.mfa_enabled:
        if not code:
            raise AuthError("mfa_required")
        if not second_factor_valid(db, user, code):
            user.failed_logins += 1
            if user.failed_logins >= settings.max_failed_logins:
                user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
                user.failed_logins = 0
            raise AuthError("invalid")
    user.failed_logins = 0
    user.locked_until = None
    return user
