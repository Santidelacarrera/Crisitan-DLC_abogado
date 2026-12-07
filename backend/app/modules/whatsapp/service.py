"""Canal WhatsApp, version 1: solo lectura, chats individuales (Plan B de docs/ASISTENTE_WHATSAPP_VOZ.md).

Cada numero esta vinculado a un usuario; un numero desconocido no recibe respuesta. La pregunta pasa por el mismo asistente que la
web (mismas herramientas de solo lectura, permisos y RLS). El texto de los mensajes se guarda cifrado y nunca va a los logs.
"""
import hashlib
import hmac
import logging
import re
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.crypto import cipher
from app.core.db import SessionLocal, bind_org, system_session, utcnow
from app.modules.assistant.llm import get_fallback_llm, get_llm
from app.modules.assistant.router import respond
from app.modules.audit import service as audit
from app.modules.identity.models import User
from app.modules.whatsapp.client import WhatsAppClient, WhatsAppError
from app.modules.whatsapp.models import WhatsAppMessage

log = logging.getLogger(__name__)

HISTORY_TURNS = 8
AUDIO_REPLY = ("Por ahora solo entiendo mensajes de texto. Las notas de voz llegaran cuando se instale el reconocimiento de voz "
               "local. Escribe tu consulta, por favor.")
UNSUPPORTED_REPLY = "Solo puedo leer mensajes de texto."
NO_PERMISSION_REPLY = "Tu usuario no tiene permiso para consultar expedientes."
FOOTER = "\n\n(Solo lectura. Para crear, editar o borrar usa la plataforma.)"


@dataclass
class Incoming:
    wamid: str
    sender: str
    kind: str
    text: str | None


def normalize_number(raw: str) -> str | None:
    digits = re.sub(r"[\s\-().+]", "", raw)
    return digits if re.fullmatch(r"\d{8,15}", digits) else None


def signature_valid(body: bytes, header: str | None) -> bool:
    if not header or not header.startswith("sha256=") or not settings.whatsapp_app_secret:
        return False
    expected = hmac.new(settings.whatsapp_app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.removeprefix("sha256="))


def parse(payload: dict) -> list[Incoming]:
    out: list[Incoming] = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            # Los avisos de entrega y lectura (statuses) no son preguntas.
            for m in value.get("messages", []):
                kind = m.get("type", "other")
                text = m.get("text", {}).get("body") if kind == "text" else None
                out.append(Incoming(wamid=m["id"], sender=m["from"], kind=kind if kind in ("text", "audio") else "other",
                                    text=text))
    return out


def _sender_ref(number: str) -> str:
    # Para auditar un numero desconocido sin guardar el numero.
    return hashlib.sha256(number.encode()).hexdigest()[:12]


def _store(db: Session, user: User, direction: str, kind: str, text: str, wamid: str | None) -> None:
    db.add(WhatsAppMessage(organization_id=user.organization_id, user_id=user.id, direction=direction, kind=kind,
                           wamid=wamid, body_enc=cipher().encrypt(text.encode()).decode()))


def _history(db: Session, user: User) -> list[dict]:
    since = utcnow() - timedelta(minutes=settings.whatsapp_session_minutes)
    rows = db.scalars(select(WhatsAppMessage).where(
        WhatsAppMessage.user_id == user.id, WhatsAppMessage.created_at >= since, WhatsAppMessage.kind == "text",
    ).order_by(WhatsAppMessage.id.desc()).limit(HISTORY_TURNS)).all()
    return [{"role": "user" if r.direction == "in" else "assistant",
             "content": cipher().decrypt(r.body_enc.encode()).decode()[:4000]} for r in reversed(rows)]


def _find_user(number: str) -> tuple[int, int] | None:
    with system_session() as db:
        row = db.execute(select(User.id, User.organization_id).where(
            User.whatsapp_number == number, User.is_active.is_(True))).first()
    return (row[0], row[1]) if row else None


def handle(message: Incoming, client: WhatsAppClient) -> None:
    number = normalize_number(message.sender)
    found = _find_user(number) if number else None
    if found is None:
        with system_session() as db:
            audit.record(db, "whatsapp.unknown_sender", org_id=None, actor_id=None, detail={"sender": _sender_ref(message.sender)})
            db.commit()
        return
    user_id, org_id = found
    with SessionLocal() as db:
        bind_org(db, org_id)
        user = db.get(User, user_id)
        if user is None or not user.is_active:
            return
        if db.scalar(select(WhatsAppMessage.id).where(WhatsAppMessage.wamid == message.wamid)) is not None:
            return  # Meta reintenta la entrega si no recibe 200 a tiempo.
        history = _history(db, user)
        _store(db, user, "in", message.kind, message.text or f"[{message.kind}]", message.wamid)
        db.commit()

        if message.kind == "audio":
            reply, detail = AUDIO_REPLY, {"kind": "audio"}
        elif message.kind != "text" or not message.text:
            reply, detail = UNSUPPORTED_REPLY, {"kind": message.kind}
        elif "cases:read" not in user.permission_codes or (settings.mfa_required and not user.mfa_enabled):
            reply, detail = NO_PERMISSION_REPLY, {"kind": "text", "denied": True}
        else:
            result = respond(db, user, message.text[:1000], history, None, get_llm(), get_fallback_llm())
            reply = result["answer"] + FOOTER
            detail = {"kind": "text", "mode": result["mode"], "tool": result.get("tool"),
                      "documents": sorted({s["id"] for s in result.get("sources", []) if s.get("type") == "document"})}

        try:
            ids = client.send_text(user.whatsapp_number, reply)
            detail["sent"] = True
        except (WhatsAppError, OSError) as exc:
            ids, detail["sent"] = [], False
            log.error("whatsapp_send_failed user=%s error=%s", user.id, type(exc).__name__ if isinstance(exc, OSError) else exc)
        _store(db, user, "out", "text", reply, ids[0] if ids else None)
        audit.record(db, "whatsapp.message", org_id=user.organization_id, actor_id=user.id, detail=detail)
        db.commit()


def purge_expired(db: Session) -> int:
    cutoff = utcnow() - timedelta(days=settings.whatsapp_retention_days)
    result = db.execute(delete(WhatsAppMessage).where(WhatsAppMessage.created_at < cutoff))
    db.commit()
    return result.rowcount or 0


def number_taken(number: str, user_id: int) -> bool:
    # El numero es unico entre organizaciones; la busqueda cruza organizaciones y solo devuelve si existe.
    with system_session() as db:
        return db.scalar(select(User.id).where(User.whatsapp_number == number, User.id != user_id)) is not None
