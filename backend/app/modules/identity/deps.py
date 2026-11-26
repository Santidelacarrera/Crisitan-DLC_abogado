import hmac
from collections.abc import Callable

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import bind_org, get_db
from app.core.security import decode_session_token
from app.modules.identity.models import User

SESSION_COOKIE = "orbit_session"
CSRF_COOKIE = "orbit_csrf"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    claims = decode_session_token(token) if token else None
    if claims is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "not_authenticated")

    if request.method not in SAFE_METHODS:
        cookie, header = request.cookies.get(CSRF_COOKIE, ""), request.headers.get("x-csrf-token", "")
        if not cookie or not hmac.compare_digest(cookie, header):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "csrf_failed")

    # El token esta firmado: fija la organizacion antes de leer nada para que RLS filtre desde la primera consulta.
    bind_org(db, claims["org"])
    user = db.get(User, int(claims["sub"]))
    if user is None or not user.is_active or user.organization_id != claims["org"]:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "not_authenticated")
    # Cambiar la contrasena sube token_version y revoca las sesiones anteriores.
    if claims.get("tv") != user.token_version:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "not_authenticated")
    return user


def require(permission: str) -> Callable[[User], User]:
    def check(user: User = Depends(current_user)) -> User:
        # Las rutas de sesion (/auth/me, configurar MFA, salir) no pasan por aqui: el usuario puede activarlo.
        if settings.mfa_required and not user.mfa_enabled:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "mfa_setup_required")
        if permission not in user.permission_codes:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "forbidden")
        return user

    return check
