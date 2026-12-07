from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.core.ratelimit import limit
from app.modules.audit import service as audit
from app.modules.identity import service as identity
from app.modules.identity.deps import require
from app.modules.identity.models import User
from app.modules.identity.router import to_out
from app.modules.identity.schemas import UserOut
from app.modules.whatsapp import service
from app.modules.whatsapp.client import get_client

router = APIRouter(prefix="/whatsapp")


class LinkIn(BaseModel):
    number: str = Field(min_length=8, max_length=24)
    code: str = Field(min_length=6, max_length=12)


def _enabled() -> None:
    if not settings.whatsapp_enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "whatsapp_disabled")


@router.get("/webhook", dependencies=[Depends(_enabled)])
def verify_webhook(mode: str = Query(alias="hub.mode"), token: str = Query(alias="hub.verify_token"),
                   challenge: str = Query(alias="hub.challenge", max_length=200)):
    # Meta confirma la URL una vez al configurarla en el panel de la aplicacion.
    if mode != "subscribe" or token != settings.whatsapp_verify_token:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "forbidden")
    return Response(content=challenge, media_type="text/plain")


@router.post("/webhook", dependencies=[Depends(_enabled), Depends(limit("whatsapp", 300, 60))])
async def receive(request: Request, background: BackgroundTasks):
    body = await request.body()
    # La URL es publica: solo se acepta lo que Meta firmo con el secreto de la aplicacion.
    if not service.signature_valid(body, request.headers.get("x-hub-signature-256")):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "invalid_signature")
    client = get_client()
    # Meta espera la respuesta en segundos; el asistente puede tardar mas, asi que responde despues.
    for message in service.parse(await request.json()):
        background.add_task(service.handle, message, client)
    return {"ok": True}


@router.post("/link", response_model=UserOut, dependencies=[Depends(limit("account", 10, 60))])
def link_number(body: LinkIn, user: User = Depends(require("cases:read")), db: Session = Depends(get_db)):
    # El numero de telefono no es autenticacion fuerte: vincularlo exige el segundo factor.
    if not user.mfa_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "mfa_required")
    if not identity.mfa_code_valid(user, body.code):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_code")
    number = service.normalize_number(body.number)
    if number is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_number")
    if service.number_taken(number, user.id):
        raise HTTPException(status.HTTP_409_CONFLICT, "number_taken")
    user.whatsapp_number = number
    audit.record(db, "whatsapp.linked", org_id=user.organization_id, actor_id=user.id, entity="user", entity_id=user.id)
    db.commit()
    return to_out(user)


@router.delete("/link", response_model=UserOut)
def unlink_number(user: User = Depends(require("cases:read")), db: Session = Depends(get_db)):
    user.whatsapp_number = None
    audit.record(db, "whatsapp.unlinked", org_id=user.organization_id, actor_id=user.id, entity="user", entity_id=user.id)
    db.commit()
    return to_out(user)
