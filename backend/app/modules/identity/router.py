import hashlib
import logging
import secrets
from datetime import timedelta

import pyotp
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db, system_db, utcnow
from app.core.mail import Mailer, get_mailer
from app.core.net import client_ip
from app.core.ratelimit import limit
from app.core.security import (
    create_session_token, encrypt_secret, hash_password, new_csrf_token, verify_password,
)
from app.modules.audit import service as audit
from app.modules.audit.models import AuditLog
from app.modules.identity import service
from app.modules.identity.deps import CSRF_COOKIE, SESSION_COOKIE, current_user, require
from sqlalchemy import delete

from app.modules.identity.models import MfaBackupCode, Organization, PasswordResetToken, Role, User
from app.modules.identity.schemas import (
    BootstrapIn, CodeIn, LoginIn, MfaDisableIn, PasswordChangeIn, PasswordResetIn, RoleIn, UserCreateIn,
    ResetConfirmIn, ResetRequestIn, UserOut, EnabledOut, PreferencesIn,
)

router = APIRouter()
log = logging.getLogger("orbit.auth")


def to_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_active=user.is_active,
        mfa_enabled=user.mfa_enabled,
        email_notifications=user.email_notifications,
        whatsapp_number=user.whatsapp_number,
        roles=sorted(r.name for r in user.roles),
        permissions=sorted(user.permission_codes),
    )


def _ip(request: Request) -> str | None:
    return client_ip(request)


def _start_session(response: Response, user: User) -> None:
    max_age = settings.session_minutes * 60
    response.set_cookie(
        SESSION_COOKIE,
        create_session_token(user.id, user.organization_id, user.token_version),
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )
    response.set_cookie(
        CSRF_COOKIE, new_csrf_token(), max_age=max_age, secure=settings.cookie_secure, samesite="lax"
    )


@router.post("/auth/bootstrap", response_model=UserOut, status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(limit("bootstrap", 10, 60))])
def bootstrap(body: BootstrapIn, request: Request, db: Session = Depends(system_db)):
    has_orgs = db.scalar(select(func.count(Organization.id))) > 0
    if has_orgs and not settings.allow_org_signup:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "signup_disabled")
    try:
        owner = service.create_organization(
            db, body.organization_name, body.email, body.full_name, body.password
        )
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "email_taken")
    audit.record(
        db, "organization.created", org_id=owner.organization_id, actor_id=owner.id,
        entity="organization", entity_id=owner.organization_id, ip=_ip(request),
    )
    db.commit()
    return to_out(owner)


@router.post("/auth/login", response_model=UserOut, dependencies=[Depends(limit("login", 30, 60))])
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(system_db)):
    try:
        user = service.authenticate(db, body.email, body.password, body.code)
    except service.AuthError as exc:
        audit.record(
            db, "auth.login_failed", org_id=None, actor_id=None,
            detail={"email": body.email.lower(), "reason": str(exc)}, ip=_ip(request),
        )
        db.commit()
        if str(exc) == "mfa_required":
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "mfa_required")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid_credentials")
    audit.record(db, "auth.login", org_id=user.organization_id, actor_id=user.id, ip=_ip(request))
    db.commit()
    _start_session(response, user)
    return to_out(user)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, user: User = Depends(current_user), db: Session = Depends(get_db)):
    # Borrar la cookie no basta: un token copiado seguiria valido hasta vencer. Subir la version revoca todas las sesiones.
    user.token_version += 1
    audit.record(db, "auth.logout", org_id=user.organization_id, actor_id=user.id, ip=_ip(request))
    db.commit()
    response.delete_cookie(SESSION_COOKIE)
    response.delete_cookie(CSRF_COOKIE)


@router.get("/auth/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return to_out(user)


@router.get("/users", response_model=list[UserOut])
def list_users(user: User = Depends(require("users:manage")), db: Session = Depends(get_db)):
    rows = db.scalars(select(User).where(User.organization_id == user.organization_id).order_by(User.id)).unique()
    return [to_out(u) for u in rows]


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    body: UserCreateIn, request: Request,
    actor: User = Depends(require("users:manage")), db: Session = Depends(get_db),
):
    try:
        created = service.create_user(
            db, actor.organization_id, body.email, body.full_name, body.password, body.role
        )
    except ValueError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "unknown_role")
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "email_taken")
    audit.record(
        db, "user.created", org_id=actor.organization_id, actor_id=actor.id,
        entity="user", entity_id=created.id, detail={"role": body.role}, ip=_ip(request),
    )
    db.commit()
    return to_out(created)


@router.patch("/users/{user_id}/deactivate", response_model=UserOut)
def deactivate_user(
    user_id: int, request: Request,
    actor: User = Depends(require("users:manage")), db: Session = Depends(get_db),
):
    target = db.get(User, user_id)
    if target is None or target.organization_id != actor.organization_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_found")
    if target.id == actor.id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "cannot_deactivate_self")
    target.is_active = False
    audit.record(
        db, "user.deactivated", org_id=actor.organization_id, actor_id=actor.id,
        entity="user", entity_id=target.id, ip=_ip(request),
    )
    db.commit()
    return to_out(target)


@router.get("/audit")
def audit_log(
    limit: int = 100,
    actor: User = Depends(require("audit:read")), db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(AuditLog)
        .where(AuditLog.organization_id == actor.organization_id)
        .order_by(AuditLog.id.desc())
        .limit(min(limit, 500))
    )
    return [
        {"id": r.id, "action": r.action, "actor_id": r.actor_id, "entity": r.entity,
         "entity_id": r.entity_id, "detail": r.detail, "created_at": r.created_at}
        for r in rows
    ]


@router.post("/auth/mfa/setup", dependencies=[Depends(limit("account", 10, 60))])
def mfa_setup(user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.mfa_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "mfa_already_enabled")
    secret = pyotp.random_base32()
    user.mfa_secret_enc = encrypt_secret(secret)
    db.commit()
    uri = pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name="ORBIT LEGAL")
    return {"secret": secret, "otpauth_uri": uri}


@router.post("/auth/mfa/enable", response_model=EnabledOut, dependencies=[Depends(limit("account", 10, 60))])
def mfa_enable(body: CodeIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not service.mfa_code_valid(user, body.code):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_code")
    user.mfa_enabled = True
    codes = service.generate_backup_codes(db, user)
    audit.record(db, "auth.mfa_enabled", org_id=user.organization_id, actor_id=user.id, ip=_ip(request))
    db.commit()
    return EnabledOut(user=to_out(user), backup_codes=codes)


@router.post("/auth/mfa/disable", response_model=UserOut, dependencies=[Depends(limit("account", 10, 60))])
def mfa_disable(body: MfaDisableIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    # Pedir tambien la contrasena evita que una sesion robada apague el segundo factor.
    if not user.mfa_enabled or not verify_password(body.password, user.password_hash) or not service.mfa_code_valid(user, body.code):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_code")
    user.mfa_enabled, user.mfa_secret_enc = False, None
    db.execute(delete(MfaBackupCode).where(MfaBackupCode.user_id == user.id))
    audit.record(db, "auth.mfa_disabled", org_id=user.organization_id, actor_id=user.id, ip=_ip(request))
    db.commit()
    return to_out(user)


@router.post("/auth/password", response_model=UserOut, dependencies=[Depends(limit("account", 10, 60))])
def change_password(
    body: PasswordChangeIn, request: Request, response: Response,
    user: User = Depends(current_user), db: Session = Depends(get_db),
):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "wrong_password")
    user.password_hash = hash_password(body.new_password)
    user.token_version += 1
    audit.record(db, "auth.password_changed", org_id=user.organization_id, actor_id=user.id, ip=_ip(request))
    db.commit()
    _start_session(response, user)
    return to_out(user)


def _managed_user(db: Session, actor: User, user_id: int) -> User:
    target = db.get(User, user_id)
    if target is None or target.organization_id != actor.organization_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_found")
    return target


@router.patch("/users/{user_id}/password", response_model=UserOut)
def reset_password(
    user_id: int, body: PasswordResetIn, request: Request,
    actor: User = Depends(require("users:manage")), db: Session = Depends(get_db),
):
    target = _managed_user(db, actor, user_id)
    target.password_hash = hash_password(body.new_password)
    target.token_version += 1
    target.failed_logins, target.locked_until = 0, None
    audit.record(db, "user.password_reset", org_id=actor.organization_id, actor_id=actor.id,
                 entity="user", entity_id=target.id, ip=_ip(request))
    db.commit()
    return to_out(target)


@router.patch("/users/{user_id}/role", response_model=UserOut)
def change_role(
    user_id: int, body: RoleIn, request: Request,
    actor: User = Depends(require("users:manage")), db: Session = Depends(get_db),
):
    target = _managed_user(db, actor, user_id)
    if target.id == actor.id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "cannot_change_own_role")
    role = db.scalar(select(Role).where(Role.organization_id == actor.organization_id, Role.name == body.role))
    if role is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "unknown_role")
    target.roles = [role]
    audit.record(db, "user.role_changed", org_id=actor.organization_id, actor_id=actor.id,
                 entity="user", entity_id=target.id, detail={"role": body.role}, ip=_ip(request))
    db.commit()
    return to_out(target)


@router.post("/users/{user_id}/mfa/reset", response_model=UserOut)
def reset_mfa(
    user_id: int, request: Request,
    actor: User = Depends(require("users:manage")), db: Session = Depends(get_db),
):
    target = _managed_user(db, actor, user_id)
    target.mfa_enabled, target.mfa_secret_enc, target.mfa_last_step = False, None, None
    db.execute(delete(MfaBackupCode).where(MfaBackupCode.user_id == target.id))
    target.token_version += 1
    audit.record(db, "user.mfa_reset", org_id=actor.organization_id, actor_id=actor.id,
                 entity="user", entity_id=target.id, ip=_ip(request))
    db.commit()
    return to_out(target)


@router.get("/auth/features")
def features():
    mail = get_mailer() is not None
    return {"password_reset": mail, "email_notifications": mail and settings.notify_email, "whatsapp": settings.whatsapp_enabled}


@router.post("/auth/password-reset/request", status_code=status.HTTP_202_ACCEPTED,
             dependencies=[Depends(limit("reset", 5, 60))])
def request_password_reset(
    body: ResetRequestIn, request: Request,
    db: Session = Depends(system_db), mailer: Mailer | None = Depends(get_mailer),
):
    # Respuesta identica exista o no la cuenta: no se puede enumerar usuarios.
    if mailer is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "email_not_configured")
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user is not None and user.is_active:
        raw = secrets.token_urlsafe(32)
        for old in db.scalars(select(PasswordResetToken).where(
                PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None))):
            old.used_at = utcnow()
        db.add(PasswordResetToken(
            user_id=user.id, token_hash=hashlib.sha256(raw.encode()).hexdigest(),
            expires_at=utcnow() + timedelta(minutes=settings.reset_token_minutes)))
        audit.record(db, "auth.password_reset_requested", org_id=user.organization_id, actor_id=user.id,
                     ip=_ip(request))
        db.commit()
        link = f"{settings.app_url}/reset-password?token={raw}"
        try:
            mailer.send(user.email, "Restablecer contrasena - ORBIT LEGAL",
                        f"Usa este enlace para elegir una nueva contrasena (vence en {settings.reset_token_minutes} minutos):\n{link}\n\nSi no lo solicitaste, ignora este mensaje.")
        except Exception:
            log.exception("reset_email_failed")
    return {"status": "accepted"}


@router.post("/auth/password-reset/confirm", status_code=status.HTTP_204_NO_CONTENT,
             dependencies=[Depends(limit("reset", 5, 60))])
def confirm_password_reset(body: ResetConfirmIn, request: Request, db: Session = Depends(system_db)):
    token = db.scalar(select(PasswordResetToken).where(
        PasswordResetToken.token_hash == hashlib.sha256(body.token.encode()).hexdigest()))
    now = utcnow()
    if token is None or token.used_at is not None or token.expires_at < now:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_token")
    user = db.get(User, token.user_id)
    token.used_at = now
    user.password_hash = hash_password(body.new_password)
    user.token_version += 1
    user.failed_logins, user.locked_until = 0, None
    audit.record(db, "auth.password_reset_completed", org_id=user.organization_id, actor_id=user.id,
                 ip=_ip(request))
    db.commit()


@router.post("/auth/mfa/backup-codes", dependencies=[Depends(limit("account", 10, 60))])
def regenerate_backup_codes(
    body: MfaDisableIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db),
):
    if not user.mfa_enabled or not verify_password(body.password, user.password_hash) or not service.mfa_code_valid(user, body.code):
        db.commit()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_code")
    codes = service.generate_backup_codes(db, user)
    audit.record(db, "auth.mfa_backup_codes_regenerated", org_id=user.organization_id, actor_id=user.id,
                 ip=_ip(request))
    db.commit()
    return {"backup_codes": codes}


@router.patch("/auth/preferences", response_model=UserOut)
def update_preferences(body: PreferencesIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    user.email_notifications = body.email_notifications
    db.commit()
    return to_out(user)
