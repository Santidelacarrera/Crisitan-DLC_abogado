import secrets
from datetime import timedelta

import jwt
from cryptography.fernet import Fernet
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.core.config import settings
from app.core.db import utcnow

_hasher = PasswordHasher()
_DUMMY_HASH = _hasher.hash("orbit-timing-equalizer")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    # Hash ficticio cuando el usuario no existe: iguala el tiempo de respuesta y evita enumerar cuentas.
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, InvalidHashError):
        return False


def encrypt_secret(value: str) -> str:
    return Fernet(settings.file_key.encode()).encrypt(value.encode()).decode()


def decrypt_secret(value: str) -> str:
    return Fernet(settings.file_key.encode()).decrypt(value.encode()).decode()


def create_session_token(user_id: int, org_id: int, version: int) -> str:
    exp = utcnow() + timedelta(minutes=settings.session_minutes)
    return jwt.encode(
        {"sub": str(user_id), "org": org_id, "tv": version, "exp": exp}, settings.secret_key, algorithm="HS256"
    )


def decode_session_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)
